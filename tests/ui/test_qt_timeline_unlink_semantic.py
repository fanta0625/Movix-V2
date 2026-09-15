"""Semantic Qt tests for the formal Timeline Unlink product closure.

Covers ``TE-REQ-049A`` / ``TE-SC-003`` with the real Widgets shell, the unique
Widgets -> Qt Quick Timeline adapter and the unique
``WorkspaceCommandRouter``: the Edit > Unlink Audio and Video product action
resolves the selected composite card, deletes only the ``AVClipLink`` through
one transaction, immediately renders two independently selectable Clips and
re-surfaces the companion-only Audio Track, and keeps Undo/Redo, Save/Reopen,
locked, non-linked and stale targets atomic and side-effect free.

The Program playhead is driven through the real Preview transport slider, so
the projects reference the existing decodable ``av_sync_preview.mp4`` fixture.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import Time, TimeRange

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA = "av_sync_preview.mp4"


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


def _base_document() -> dict[str, object]:
    return json.loads(
        (_FIXTURES / "av_sync_preview_project.movix.json").read_text(
            encoding="utf-8"
        )
    )


def _write_fixture_project(
    path: Path,
    *,
    video_items: list[dict[str, object]],
    audio_items: list[dict[str, object]],
    links: list[dict[str, str]],
    extra_tracks: list[dict[str, object]] | None = None,
) -> Path:
    shutil.copy2((_FIXTURES / _MEDIA).resolve(), path.parent / _MEDIA)
    data = _base_document()
    data["timeline"]["tracks"][0]["items"] = video_items
    data["timeline"]["tracks"][1]["items"] = audio_items
    if extra_tracks:
        data["timeline"]["tracks"].extend(extra_tracks)
    data["timeline"]["av_clip_links"] = links
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _linked_project_file(path: Path) -> Path:
    return _write_fixture_project(
        path,
        video_items=[
            _media_item(
                "clip-v1",
                "video-stream-0",
                source_start=1,
                duration=4,
                timeline_start=1,
            )
        ],
        audio_items=[
            _media_item(
                "clip-a1",
                "audio-stream-1",
                source_start=1,
                duration=4,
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


def _video_project_file(path: Path) -> Path:
    return _write_fixture_project(
        path,
        video_items=[
            _media_item(
                "clip-v1",
                "video-stream-0",
                source_start=1,
                duration=4,
                timeline_start=1,
            )
        ],
        audio_items=[],
        links=[],
    )


def _multi_companion_project_file(path: Path) -> Path:
    """Build V1 with two linked companions on the hidden A1 and A2 tracks."""

    return _write_fixture_project(
        path,
        video_items=[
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
        ],
        audio_items=[
            _media_item(
                "clip-a1",
                "audio-stream-1",
                source_start=1,
                duration=2,
                timeline_start=1,
            ),
        ],
        extra_tracks=[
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
                    )
                ],
            }
        ],
        links=[
            {
                "id": "link-1",
                "video_clip_id": "clip-v1",
                "audio_clip_id": "clip-a1",
            },
            {
                "id": "link-2",
                "video_clip_id": "clip-v2",
                "audio_clip_id": "clip-a2",
            },
        ],
    )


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


def _unlink_action(window: object):
    action = window._actions["unlink"]
    edit_menu = window._window_chrome.edit_menu
    assert action in edit_menu.actions()
    return action


def _tokens_by_clip(timeline) -> dict[str, frozenset[str]]:
    tokens = timeline.selected_card_tokens()
    return {
        clip_id: tokens[timeline.card_key_for_clip(clip_id)]
        for clip_id in ("clip-v1", "clip-a1")
        if timeline.card_key_for_clip(clip_id) in tokens
    }


def _seek_and_wait(workspace, timeline, target: Time) -> Time:
    workspace.preview().seek_to_time(target)
    workspace.wait_for(
        lambda: timeline.playhead() >= target,
        description="Program playhead to reach the requested time",
        observe=timeline.playhead,
    )
    return timeline.playhead()


def _router_selection(window: object) -> tuple[tuple[str, ...], str | None]:
    router = window._command_router
    target = router.snapshot().current_target
    assert target is not None
    projection = router._projection.tab_projection(target)
    assert projection is not None
    selection = projection.interaction.selection
    assert selection is not None
    return selection.selected_clip_ids, selection.primary_clip_id


def _assert_consistent_single_selection(
    window: object,
    timeline,
    clip_id: str,
) -> None:
    """Router selection, Qt selected IDs and card highlight must agree."""
    assert _router_selection(window) == ((clip_id,), clip_id)
    assert timeline.root._selected_clip_ids == (clip_id,)
    assert timeline.selected_card_tokens() == {
        timeline.card_key_for_clip(clip_id): frozenset(
            {"selected", "primary"}
        )
    }


def test_semantic_unlink_splits_the_card_and_reveals_the_audio_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project_file(tmp_path / "unlink.movix"),
        )
        before = session.observe()
        before_video = before.project.timeline.get_item("clip-v1")
        before_audio = before.project.timeline.get_item("clip-a1")
        assert timeline.rendered_card_keys() == (
            timeline.card_key_for_clip("clip-v1"),
        )
        assert timeline.visible_track_ids() == ("v1",)
        playhead = _seek_and_wait(workspace, timeline, Time.seconds(2))

        timeline.select_clip("clip-v1")
        assert _unlink_action(window).isEnabled()

        timeline.open_product_edit_menu()
        assert _unlink_action(window).isEnabled()
        timeline.click_unlink_menu_action()

        after = session.observe()
        timeline_after = after.project.timeline
        assert timeline_after.av_clip_links == ()
        # Only the link is removed: both members keep their exact values.
        assert timeline_after.get_item("clip-v1") == before_video
        assert timeline_after.get_item("clip-a1") == before_audio
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == (
            before.state.project_revision + 1
        )
        assert after.state.is_dirty is True

        # The single composite card immediately becomes two independent cards
        # and the companion-only Audio Track re-surfaces.
        assert len(timeline.rendered_card_keys()) == 2
        assert timeline.card_key_for_clip(
            "clip-v1"
        ) != timeline.card_key_for_clip("clip-a1")
        assert set(timeline.visible_track_ids()) == {"v1", "a1"}
        assert timeline.root._selected_clip_ids == ("clip-v1",)
        tokens = _tokens_by_clip(timeline)
        assert tokens == {"clip-v1": frozenset({"selected", "primary"})}
        assert timeline.playhead() == playhead
        assert _unlink_action(window).isEnabled() is False

        # Each Clip is now independently selectable.
        timeline.select_clip("clip-a1")
        assert timeline.root._selected_clip_ids == ("clip-a1",)
        assert timeline.selected_card_tokens() == {
            timeline.card_key_for_clip("clip-a1"): frozenset(
                {"selected", "primary"}
            )
        }
        timeline.select_clip("clip-v1")
        assert timeline.root._selected_clip_ids == ("clip-v1",)
    finally:
        _dispose(window, qt_application)


def test_semantic_unlink_undo_collapses_and_redo_expands(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _, timeline, session = _open(
            window,
            qt_application,
            _linked_project_file(tmp_path / "undo_redo.movix"),
        )
        timeline.select_clip("clip-v1")
        timeline.unlink_from_product_menu()
        assert session.observe().project.timeline.av_clip_links == ()
        assert len(timeline.rendered_card_keys()) == 2

        # Independently selecting the Audio member leaves the owner holding the
        # Audio Clip while the pair is unlinked.
        timeline.select_clip("clip-a1")
        assert _router_selection(window) == (("clip-a1",), "clip-a1")
        assert timeline.root._selected_clip_ids == ("clip-a1",)

        timeline.click_undo()
        restored = session.observe().project.timeline
        link = restored.get_av_clip_link("link-1")
        assert link is not None
        assert (link.video_clip_id, link.audio_clip_id) == (
            "clip-v1",
            "clip-a1",
        )
        assert len(timeline.rendered_card_keys()) == 1
        # TE-REQ-026: the interaction owner normalizes the restored link so the
        # whole composite card is selected with its Video member as primary.
        # Router selection, Qt selected IDs and the single card highlight
        # agree.
        _assert_consistent_single_selection(window, timeline, "clip-v1")

        timeline.click_redo()
        assert session.observe().project.timeline.av_clip_links == ()
        assert len(timeline.rendered_card_keys()) == 2
        # Redo keeps the normalized Video selection; no hidden Audio primary is
        # reintroduced when the pair becomes two independent Clips again.
        _assert_consistent_single_selection(window, timeline, "clip-v1")
    finally:
        _dispose(window, qt_application)


def test_semantic_unlink_undo_then_edit_acts_on_the_composite_card(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _, timeline, session = _open(
            window,
            qt_application,
            _linked_project_file(tmp_path / "undo_edit.movix"),
        )
        timeline.select_clip("clip-v1")
        timeline.unlink_from_product_menu()
        timeline.select_clip("clip-a1")
        timeline.click_undo()
        _assert_consistent_single_selection(window, timeline, "clip-v1")

        # A subsequent real edit therefore resolves the whole linked pair and
        # never a hidden Audio member.
        before = session.observe()
        timeline.press_delete_key()

        after = session.observe()
        timeline_after = after.project.timeline
        assert timeline_after.av_clip_links == ()
        # ``TE-REQ-017``: deleting the last Clips also clears the now-empty
        # Tracks in the same transaction.
        assert timeline_after.tracks == ()
        assert (
            after.editing.history.cursor
            == before.editing.history.cursor + 1
        )
        assert after.editing.history.next_redo is None
    finally:
        _dispose(window, qt_application)


def test_semantic_unlink_multi_companion_reveals_only_the_unlinked_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _, timeline, session = _open(
            window,
            qt_application,
            _multi_companion_project_file(tmp_path / "multi.movix"),
        )
        # Two hidden companions collapse into two composite cards on V1.
        assert timeline.visible_track_ids() == ("v1",)
        assert len(timeline.rendered_card_keys()) == 2

        timeline.select_clip("clip-v1")
        timeline.unlink_from_product_menu()

        timeline_after = session.observe().project.timeline
        assert timeline_after.find_av_clip_link_for_clip("clip-v1") is None
        assert timeline_after.find_av_clip_link_for_clip("clip-v2") is not None
        # Only A1 becomes visible; A2 stays hidden behind its own link and the
        # remaining V2/A2 pair still projects one composite card.
        assert set(timeline.visible_track_ids()) == {"v1", "a1"}
        assert len(timeline.rendered_card_keys()) == 3
        assert timeline.root._selected_clip_ids == ("clip-v1",)
    finally:
        _dispose(window, qt_application)


def test_semantic_unlink_rejects_a_locked_companion(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _, timeline, session = _open(
            window,
            qt_application,
            _linked_project_file(tmp_path / "locked.movix"),
        )
        timeline.select_clip("clip-v1")
        # Lock the hidden A1 companion through its real track-header control.
        timeline.toggle_track_audio_lock(
            timeline.track_index("v1"),
            audio_track_id="A1",
        )
        assert timeline.track_audio_lock_active(
            timeline.track_index("v1"),
            audio_track_id="A1",
        )
        before = session.observe()
        selection_before = timeline.root._selected_clip_ids

        timeline.unlink_from_product_menu()

        after = session.observe()
        assert len(after.project.timeline.av_clip_links) == 1
        assert (
            after.editing.history.entry_count
            == before.editing.history.entry_count
        )
        assert after.state.project_revision == before.state.project_revision
        assert after.project.timeline.tracks == before.project.timeline.tracks
        assert len(timeline.rendered_card_keys()) == 1
        assert timeline.root._selected_clip_ids == selection_before
    finally:
        _dispose(window, qt_application)


def test_semantic_unlink_entry_is_disabled_for_a_non_linked_target(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "non_linked.movix"),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        action = _unlink_action(window)
        assert action.isEnabled() is False

        # A real user cannot commit from the disabled Edit menu entry.
        timeline.open_product_edit_menu()
        assert action.isEnabled() is False
        timeline.click_unlink_menu_action()
        timeline.dismiss_product_menu()

        after = session.observe()
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is False
        assert after.project.timeline.av_clip_links == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_unlink_stale_target_is_zero_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.app import CommandId, WorkspaceCommandInvocation
    from movix.editing import (
        ProjectEditRequest,
        ProjectEditStatus,
        SetTrackLockEdit,
    )
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _, timeline, session = _open(
            window,
            qt_application,
            _linked_project_file(tmp_path / "stale.movix"),
        )
        timeline.select_clip("clip-v1")
        router = window._command_router
        stale_target = router.snapshot().current_target

        # Advance the Project through the owner between the captured target and
        # the command, so the Router must reject the stale correlation.
        advanced = session.editing.execute(
            ProjectEditRequest(
                expected=session.editing.observe().version,
                operations=(SetTrackLockEdit("a1", True),),
                name="Advance session",
            )
        )
        assert advanced.status is ProjectEditStatus.COMMITTED
        before = session.observe()
        selection_before = timeline.root._selected_clip_ids

        result = router.dispatch(
            WorkspaceCommandInvocation(
                f"unlink-stale-{uuid4().hex}",
                CommandId.EDIT_UNLINK,
                router.snapshot().workspace_revision,
                target=stale_target,
            )
        )

        assert result.status.value == "command_state_stale"
        after = session.observe()
        assert after.state.project_revision == before.state.project_revision
        assert len(after.project.timeline.av_clip_links) == 1
        assert timeline.root._selected_clip_ids == selection_before
    finally:
        _dispose(window, qt_application)
