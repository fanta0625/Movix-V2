"""Semantic Qt tests for the card-face Timeline Blade (razor) product path.

Covers the remaining ``TE-REQ-058`` / ``TE-SC-009`` UI gap: the formal Qt Quick
Timeline exposes a session-only Blade tool button, and a real pointer click on
a card-interior frame resolves the opaque card, the hit frame and a typed
``SplitClipIntent``. The intent reaches the unique ``WorkspaceCommandRouter``
``EDIT_SPLIT`` owner, so a single Clip or a linked A/V composite card commits
exactly one atomic ``SplitClipEdit`` with the same result as the Edit > Split
menu action and its ``Ctrl+B`` shortcut.

Edge, gap, EOS, locked and non-frame positions keep the last legal state: no
history, revision, dirty flag, selection change or second visible card.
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


def _linked_project_file(path: Path) -> Path:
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
        audio_items=[
            _media_item(
                "clip-a1",
                "audio-stream-1",
                source_start=1,
                duration=3,
                timeline_start=1,
            )
        ],
        links=[
            {
                "id": "link-1",
                "video_clip_id": "clip-v1",
                "audio_clip_id": "clip-a1",
            }
        ],
    )


def _multi_companion_project_file(path: Path) -> Path:
    """Build V1 with two hidden linked audio companions A1 and A2."""

    shutil.copy2((_FIXTURES / _MEDIA).resolve(), path.parent / _MEDIA)
    data = json.loads(
        (_FIXTURES / "av_sync_preview_project.movix.json").read_text(
            encoding="utf-8"
        )
    )
    tracks = data["timeline"]["tracks"]
    tracks[0]["items"] = [
        _media_item(
            "clip-v1",
            "video-stream-0",
            source_start=1,
            duration=2,
            timeline_start=1,
        ),
        _media_item(
            "clip-v2",
            "video-stream-0",
            source_start=5,
            duration=2,
            timeline_start=5,
        ),
    ]
    tracks[1]["items"] = [
        _media_item(
            "clip-a1",
            "audio-stream-1",
            source_start=1,
            duration=2,
            timeline_start=1,
        ),
    ]
    tracks.append(
        {
            "id": "a2",
            "name": "A2",
            "kind": "audio",
            "locked": False,
            "sync_locked": True,
            "muted": False,
            "soloed": False,
            "metadata": {},
            "items": [
                _media_item(
                    "clip-a2",
                    "audio-stream-1",
                    source_start=5,
                    duration=2,
                    timeline_start=5,
                ),
            ],
        }
    )
    data["timeline"]["av_clip_links"] = [
        {"id": "link-1", "video_clip_id": "clip-v1", "audio_clip_id": "clip-a1"},
        {"id": "link-2", "video_clip_id": "clip-v2", "audio_clip_id": "clip-a2"},
    ]
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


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


def _right_sibling(timeline_after, parent_id: str, at: Time):
    track = next(
        track
        for track in timeline_after.tracks
        if any(item.id == parent_id for item in track.items)
    )
    return next(
        item
        for item in track.items
        if item.id != parent_id and item.timeline_range.start == at
    )


def test_blade_single_clip_click_splits_at_the_hit_frame(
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
        before = session.observe()
        scale = timeline.viewport_scale()
        timeline.toggle_blade()
        assert timeline.blade_enabled() is True
        assert timeline.blade_button().isChecked() is True
        # Toggling the tool is session-only UI state: no Project mutation.
        assert session.observe().state.project_revision == before.state.project_revision
        assert session.observe().state.is_dirty is False

        start_x, end_x = timeline.card_content_bounds("clip-v1")
        midpoint = start_x + (end_x - start_x) / 2
        timeline.click_clip_content_x("clip-v1", midpoint)

        after = session.observe()
        timeline_after = after.project.timeline
        left = timeline_after.get_item("clip-v1")
        right = _right_sibling(timeline_after, "clip-v1", Time.seconds(3))
        assert left.timeline_range == TimeRange(
            Time.seconds(1),
            Time.seconds(2),
        )
        assert right.timeline_range == TimeRange(Time.seconds(3), Time.seconds(2))
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.state.is_dirty is True
        # TE-REQ-051: the left keeps the original identity as primary and the
        # new right-side result is jointly highlighted.
        assert timeline.root._selected_clip_ids == ("clip-v1", right.id)
        tokens = timeline.selected_card_tokens()
        assert tokens[timeline.card_key_for_clip("clip-v1")] == frozenset(
            {"selected", "primary"}
        )
        assert tokens[timeline.card_key_for_clip(right.id)] == frozenset(
            {"selected"}
        )
        assert timeline.playhead() == Time.seconds(3)
        assert timeline.viewport_scale() == scale
        assert timeline.root.has_active_drag is False
        assert timeline.root.has_active_blade is False
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_blade_click_normalizes_the_hit_position_to_the_nearest_edit_frame(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "normalize.movix"),
        )
        timeline.toggle_blade()
        # Park the playhead away from the razor so the split cannot reuse it.
        _seek_and_wait(workspace, timeline, Time.seconds(2))
        assert timeline.playhead() == Time.seconds(2)

        start_x, end_x = timeline.card_content_bounds("clip-v1")
        pixels_per_second = timeline.pixels_per_second()
        # The Clip starts at 1s, so 2s plus a few pixels lands between frames.
        target_x = start_x + pixels_per_second * 2 + 3
        assert start_x < target_x < end_x
        point = timeline.click_clip_content_x("clip-v1", target_x)

        expected = timeline.time_for_window_x(point.x())
        assert expected != Time.seconds(2)
        assert Time.seconds(1) < expected < Time.seconds(4)
        timeline_after = session.observe().project.timeline
        right = _right_sibling(timeline_after, "clip-v1", expected)
        assert right.timeline_range.start == expected
    finally:
        _dispose(window, qt_application)


def test_blade_linked_composite_card_splits_the_pair_once(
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
        timeline.toggle_blade()
        timeline.click_clip_frame("clip-v1", 0.5)

        timeline_after = session.observe().project.timeline
        assert len(timeline_after.av_clip_links) == 2
        left_link = timeline_after.find_av_clip_link_for_clip("clip-v1")
        assert left_link is not None and left_link.id == "link-1"
        right_link = next(
            link for link in timeline_after.av_clip_links if link.id != "link-1"
        )
        video = timeline_after.get_item(right_link.video_clip_id)
        audio = timeline_after.get_item(right_link.audio_clip_id)
        at = video.timeline_range.start
        assert video.timeline_range == audio.timeline_range
        assert video.timeline_range == TimeRange(at, Time.seconds(4) - at)
        # One card per side: the linked companion never becomes a second card.
        assert len(timeline.rendered_card_keys()) == 2
        assert session.observe().editing.history.entry_count == 1
        assert timeline.root._selected_clip_ids == (
            "clip-v1",
            right_link.video_clip_id,
        )
        tokens = timeline.selected_card_tokens()
        assert tokens[timeline.card_key_for_clip("clip-v1")] == frozenset(
            {"selected", "primary"}
        )
        assert tokens[timeline.card_key_for_clip(right_link.video_clip_id)] == (
            frozenset({"selected"})
        )
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize(
    "target",
    ("start", "end", "gap", "eos"),
)
def test_blade_rejects_edge_gap_and_eos_without_mutation(
    qt_application: object,
    tmp_path: Path,
    target: str,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(
                tmp_path / f"reject-{target}.movix",
                with_neighbor=True,
            ),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        timeline.toggle_blade()
        start_x, end_x = timeline.card_content_bounds("clip-v1")
        neighbor_start, _neighbor_end = timeline.card_content_bounds("clip-v2")
        if target == "start":
            timeline.click_clip_content_x("clip-v1", start_x)
        elif target == "end":
            timeline.click_clip_content_x("clip-v1", end_x)
        elif target == "gap":
            timeline.click_clip_content_x(
                "clip-v1",
                end_x + (neighbor_start - end_x) / 2,
            )
        else:
            timeline.click_clip_content_x("clip-v2", _neighbor_end + 40)

        after = session.observe()
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
        assert after.project.timeline.get_track("v1").items == (
            before.project.timeline.get_track("v1").items
        )
        # The last legal selection is preserved.
        assert timeline.root._selected_clip_ids == ("clip-v1",)
        assert len(timeline.rendered_card_keys()) == 2
    finally:
        _dispose(window, qt_application)


def test_blade_rejects_locked_clip_without_selection_change(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project_file(tmp_path / "locked.movix"),
        )
        timeline.select_clip("clip-v1")
        timeline.toggle_track_lock(timeline.track_index("v1"))
        workspace.wait_for(
            lambda: session.observe().project.timeline.get_track("v1").locked
            is True,
            description="V1 to become locked",
        )
        timeline.toggle_blade()
        before = session.observe()

        timeline.click_clip_frame("clip-v1", 0.5)

        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty == before.state.is_dirty
        assert len(after.project.timeline.av_clip_links) == 1
        assert after.project.timeline.get_item("clip-v1").timeline_range == (
            TimeRange(Time.seconds(1), Time.seconds(3))
        )
        # Locked razor targets do not disturb the last legal selection.
        assert timeline.root._selected_clip_ids == ("clip-v1",)
    finally:
        _dispose(window, qt_application)


def test_blade_rejects_locked_audio_companion_without_mutation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project_file(tmp_path / "locked-companion.movix"),
        )
        timeline.select_clip("clip-v1")
        video_index = timeline.track_index("v1")
        timeline.toggle_track_audio_lock(video_index, companion_index=0)
        workspace.wait_for(
            lambda: timeline.track_audio_lock_active(
                timeline.track_index("v1"),
                companion_index=0,
            )
            is True,
            description="A1 companion to become locked",
        )
        timeline.toggle_blade()
        before = session.observe()

        timeline.click_clip_frame("clip-v1", 0.5)

        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert len(after.project.timeline.av_clip_links) == 1
        assert timeline.root._selected_clip_ids == ("clip-v1",)
    finally:
        _dispose(window, qt_application)


def test_blade_escape_cancels_the_pending_razor(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "escape.movix"),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        timeline.toggle_blade()

        timeline.press_clip_frame("clip-v1", 0.5)
        assert timeline.root.has_active_blade is True
        assert timeline.blade_razor_visual().get("active") is True
        timeline.cancel_blade_with_escape()
        assert timeline.root.has_active_blade is False
        assert timeline.blade_razor_visual() == {}

        after = session.observe()
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
        assert after.project.timeline.get_track("v1").items == (
            before.project.timeline.get_track("v1").items
        )
        assert timeline.root._selected_clip_ids == ("clip-v1",)

        # The same tab still commits exactly once after the cancelled razor.
        timeline.click_clip_frame("clip-v1", 0.5)
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_blade_drag_cancels_the_razor_without_history(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "drag-cancel.movix"),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        timeline.toggle_blade()
        timeline.press_clip_frame("clip-v1", 0.4)
        assert timeline.root.has_active_blade is True
        timeline.move_drag_pointer(dx=30.0)
        assert timeline.root.has_active_blade is False
        timeline.release_drag_pointer()

        after = session.observe()
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert after.project.timeline.get_track("v1").items == (
            before.project.timeline.get_track("v1").items
        )
        # A fresh razor click still commits exactly once afterwards.
        timeline.click_clip_frame("clip-v1", 0.4)
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_blade_does_not_split_the_playhead_or_duplicate_the_audio_card(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project_file(tmp_path / "one-hit.movix"),
        )
        # Park the playhead far from the razor click.
        _seek_and_wait(workspace, timeline, Time.seconds(1))
        timeline.toggle_blade()
        timeline.click_clip_frame("clip-v1", 0.75)

        after = session.observe()
        assert after.editing.history.entry_count == 1
        timeline_after = after.project.timeline
        assert len(timeline_after.av_clip_links) == 2
        # Exactly one split of the pair, never a second Audio-only card.
        assert len(timeline.rendered_card_keys()) == 2
        selected = timeline.root._selected_clip_ids
        assert len(selected) == 2
        assert selected[0] == "clip-v1"
        video_card_keys = {
            timeline.card_key_for_clip(link.video_clip_id)
            for link in timeline_after.av_clip_links
        }
        assert set(timeline.rendered_card_keys()) == video_card_keys
    finally:
        _dispose(window, qt_application)


def test_blade_matches_the_ctrl_b_split_result(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    blade_window = WorkspaceWindow()
    menu_window = WorkspaceWindow()
    try:
        blade_workspace, blade_timeline, blade_session = _open(
            blade_window,
            qt_application,
            _linked_project_file(tmp_path / "blade.movix"),
        )
        blade_timeline.toggle_blade()
        blade_timeline.click_clip_frame("clip-v1", 0.5)

        menu_workspace, menu_timeline, menu_session = _open(
            menu_window,
            qt_application,
            _linked_project_file(tmp_path / "menu.movix"),
        )
        menu_timeline.select_clip("clip-v1")
        _seek_and_wait(menu_workspace, menu_timeline, blade_timeline.playhead())
        assert _split_action(menu_window).isEnabled()
        menu_timeline.split_from_product_menu()

        def _shape(session):
            project = session.observe().project.timeline
            return tuple(
                (
                    track.id,
                    tuple(
                        (
                            item.timeline_range.start,
                            item.timeline_range.duration,
                        )
                        for item in track.items
                    ),
                )
                for track in project.tracks
            )

        blade_after = blade_session.observe()
        menu_after = menu_session.observe()
        assert blade_after.editing.history.entry_count == 1
        assert menu_after.editing.history.entry_count == 1
        # The generated right-side identities differ, but the resulting
        # Timeline shape and linked pairing must be identical.
        assert _shape(blade_session) == _shape(menu_session)
        assert (
            len(blade_after.project.timeline.av_clip_links)
            == len(menu_after.project.timeline.av_clip_links)
            == 2
        )
        assert blade_timeline.playhead() == menu_timeline.playhead()
    finally:
        _dispose(blade_window, qt_application)
        _dispose(menu_window, qt_application)


def test_blade_undo_redo_and_save_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _linked_project_file(tmp_path / "save.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        timeline.toggle_blade()
        timeline.click_clip_frame("clip-v1", 0.5)
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="blade commit before save",
        )
        right_link_id = next(
            link.id
            for link in session.observe().project.timeline.av_clip_links
            if link.id != "link-1"
        )
        at = session.observe().project.timeline.get_item("clip-v1").timeline_range.end

        timeline.click_undo()
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.av_clip_links) == 1,
            description="undo collapses the blade split",
        )
        assert session.observe().state.is_dirty is False
        timeline.click_redo()
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.av_clip_links) == 2,
            description="redo restores the blade split",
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


def test_blade_is_isolated_across_tabs(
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
        timeline_a.toggle_blade()
        timeline_a.click_clip_frame("clip-v1", 0.5)
        session_a = window.workspace.get_project_session(
            tab_id=tabs[0].tab_id,
            session_id=tabs[0].session_id,
        )
        assert session_a.observe().editing.history.entry_count == 1

        # Tab B is untouched and its own adapter is not in razor mode.
        window.tab_widget.setCurrentWidget(runtime_b.page)
        qt_application.processEvents()
        session_b = window.workspace.get_project_session(
            tab_id=tabs[1].tab_id,
            session_id=tabs[1].session_id,
        )
        assert session_b.observe().editing.history.entry_count == 0
        assert len(session_b.observe().project.timeline.get_track("v1").items) == 1
        timeline_b = workspace.timeline()
        workspace.wait_for(
            lambda: timeline_b.visible_track_count() >= 1,
            description="B tracks to render",
        )
        assert timeline_b.blade_enabled() is False

        # Switching back to A cancels any transient capture but keeps the
        # already committed edit and the tab-local tool preference.
        window.tab_widget.setCurrentWidget(runtime_a.page)
        qt_application.processEvents()
        timeline_a = workspace.timeline()
        workspace.wait_for(
            lambda: timeline_a.visible_track_count() >= 1,
            description="A tracks to render again",
        )
        assert timeline_a.blade_enabled() is True
        assert timeline_a.root.has_active_blade is False
        assert session_a.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_blade_razor_preview_is_cleared_on_tab_switch(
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
        timeline_a = workspace.timeline()
        workspace.wait_for(
            lambda: timeline_a.visible_track_count() >= 1,
            description="A tracks to render",
        )
        timeline_a.toggle_blade()
        timeline_a.press_clip_frame("clip-v1", 0.5)
        assert timeline_a.root.has_active_blade is True

        window.tab_widget.setCurrentWidget(runtime_b.page)
        qt_application.processEvents()
        assert timeline_a.root.has_active_blade is False
        assert timeline_a.root._blade_visual is None
        session_a = window.workspace.get_project_session(
            tab_id=tabs[0].tab_id,
            session_id=tabs[0].session_id,
        )
        assert session_a.observe().editing.history.entry_count == 0

        # Returning to A shows no stale razor and keeps the last legal state.
        window.tab_widget.setCurrentWidget(runtime_a.page)
        qt_application.processEvents()
        timeline_a = workspace.timeline()
        workspace.wait_for(
            lambda: timeline_a.visible_track_count() >= 1,
            description="A tracks to render again",
        )
        assert timeline_a.root.has_active_blade is False
        assert timeline_a.blade_razor_visual() == {}
        assert session_a.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_blade_revision_change_before_release_is_zero_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from uuid import uuid4

    from movix.app import (
        CommandId,
        CommandResultStatus,
        SetTrackLockCommandPayload,
        WorkspaceCommandInvocation,
    )
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _multi_companion_project_file(tmp_path / "stale.movix"),
        )
        timeline.toggle_blade()
        timeline.press_clip_frame("clip-v1", 0.5)
        assert timeline.root.has_active_blade is True
        playhead_before = timeline.playhead()
        selection_before = timeline.root._selected_clip_ids
        history_before_edit = session.observe().editing.history.entry_count
        links_before = len(session.observe().project.timeline.av_clip_links)

        # A real Project mutation lands on the other companion track through the
        # unique router while the razor is still held; the target card stays
        # present and legal, so only the frozen press correlation differs.
        router = window._command_router
        result = router.dispatch(
            WorkspaceCommandInvocation(
                f"blade-stale-{uuid4().hex}",
                CommandId.EDIT_SET_TRACK_LOCK,
                router.snapshot().workspace_revision,
                target=router.snapshot().current_target,
                payload=SetTrackLockCommandPayload("a2", True),
            )
        )
        assert result.status is CommandResultStatus.EXECUTED
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count
            == history_before_edit + 1,
            description="the companion lock to commit",
        )
        after_edit = session.observe()
        assert after_edit.project.timeline.get_track("a2").locked is True
        # The adapter still holds its accepted-envelope correlation; the router
        # has already advanced, so the shell must reject the stale release.
        assert timeline.root.has_active_blade is True

        # Releasing the stale razor must not create a split, move the playhead
        # or change the selection.
        timeline.release_drag_pointer()
        after = session.observe()
        assert after.editing.history.entry_count == (
            after_edit.editing.history.entry_count
        )
        assert after.state.project_revision == after_edit.state.project_revision
        assert timeline.playhead() == playhead_before
        assert timeline.root._selected_clip_ids == selection_before
        assert timeline.root.has_active_blade is False
        assert len(after.project.timeline.av_clip_links) == links_before
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_blade_second_companion_lock_is_independent(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _multi_companion_project_file(tmp_path / "companions.movix"),
        )
        # A1 (first companion) carries the left pair; A2 (second companion)
        # carries the right pair. Lock only A2.
        video_index = timeline.track_index("v1")
        assert len(timeline.rendered_card_keys()) == 2
        timeline.toggle_track_audio_lock(video_index, companion_index=1)
        workspace.wait_for(
            lambda: timeline.track_audio_lock_active(
                timeline.track_index("v1"),
                companion_index=1,
            )
            is True,
            description="A2 companion to become locked",
        )
        timeline.toggle_blade()
        after_lock = session.observe()

        # The A1 pair still splits through its unlocked companion.
        timeline.click_clip_frame("clip-v1", 0.5)
        after_split = session.observe()
        assert after_split.editing.history.entry_count == (
            after_lock.editing.history.entry_count + 1
        )
        assert len(after_split.project.timeline.av_clip_links) == 3
        selection_after_split = timeline.root._selected_clip_ids

        # The A2 pair is a razor no-op even though it is the second companion.
        timeline.click_clip_frame("clip-v2", 0.5)
        after_locked = session.observe()
        assert (
            after_locked.editing.history.entry_count
            == after_split.editing.history.entry_count
        )
        assert (
            after_locked.state.project_revision
            == after_split.state.project_revision
        )
        assert timeline.root._selected_clip_ids == selection_after_split
        assert after_locked.project.timeline.get_item("clip-v2").timeline_range == (
            TimeRange(Time.seconds(5), Time.seconds(2))
        )
    finally:
        _dispose(window, qt_application)


def test_blade_razor_matches_the_normalized_split_point(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "razor.movix"),
        )
        timeline.toggle_blade()
        start_x, end_x = timeline.card_content_bounds("clip-v1")
        pixels_per_second = timeline.pixels_per_second()
        # The Clip starts at 1s; 2s plus a few pixels sits between frames.
        target_x = start_x + pixels_per_second * 2 + 3
        assert start_x < target_x < end_x
        point = timeline.press_clip_content_x("clip-v1", target_x)

        expected_at = timeline.time_for_window_x(point.x())
        expected_x = float(expected_at.to_fraction() * pixels_per_second)
        razor = timeline.blade_razor_visual()
        assert razor.get("active") is True
        assert razor["x"] == pytest.approx(expected_x, abs=1e-6)
        assert razor["visualKey"] == timeline.card_key_for_clip("clip-v1")

        timeline.release_drag_pointer()
        timeline_after = session.observe().project.timeline
        right = _right_sibling(timeline_after, "clip-v1", expected_at)
        assert right.timeline_range.start == expected_at
        assert timeline.root._selected_clip_ids == ("clip-v1", right.id)
    finally:
        _dispose(window, qt_application)
