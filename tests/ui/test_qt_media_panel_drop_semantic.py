"""Semantic Qt tests for Media Panel -> Timeline drag-to-place closure.

Covers ``TE-REQ-046``-``TE-REQ-051``, ``TE-REQ-021A``, ``TE-REQ-047``,
``MA-SC-026`` and ``OPEN-025``:

- Real pointer path: press a Media Panel Asset row, cross the Widgets/Qt Quick
  boundary, hover the Timeline, release, and commit through the production
  Router/ProjectSession.
- Video-only, Audio-only, unique linked A/V, and explicit multi-stream choice.
- Non-zero time after zoom and scroll, ghost/commit exact agreement.
- Collision, locked target, missing companion target, incompatible lane.
- Async fresh admission: pending, cancel, stale, late delivery.
- One history entry, Undo/Redo, Save/Reopen, selection/focus/playhead/zoom.
- Multi-tab isolation and cross-tab drag rejection.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import time
from typing import Any

import pytest

from movix.core import (
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
    TrackKind,
    target_project_from_v04_bytes,
)
from movix.ui.qt import WorkspaceWindow

from tests.ui.support.semantic import WorkspaceDriver


pytest.importorskip("PySide6")


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def _flavor() -> MediaPathFlavor:
    import os

    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    if application is not None:
        application.processEvents()


def _empty_sequence_project(
    tmp_path: Path,
    filename: str = "drop-empty.movix.json",
    *,
    media: str = "av_sync_preview.mp4",
) -> Path:
    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    target = tmp_path / filename
    with open(
        _FIXTURES / "av_sync_preview_project.movix.json",
        "r",
        encoding="utf-8",
    ) as handle:
        data = json.load(handle)
    for track in data["timeline"]["tracks"]:
        track["items"] = []
    data["timeline"]["av_clip_links"] = []
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _copy_project(
    tmp_path: Path,
    project: str,
    *media: str,
) -> Path:
    for name in media:
        shutil.copy2((_FIXTURES / name).resolve(), tmp_path / name)
    target = tmp_path / project
    shutil.copy2((_FIXTURES / project).resolve(), target)
    return target


def _session(window: WorkspaceWindow) -> Any:
    target = window._command_router.snapshot().current_target
    assert target is not None
    return window._workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _track_items(window: WorkspaceWindow, track_id: str) -> tuple[Any, ...]:
    return tuple(_session(window).observe().project.timeline.get_track(track_id).items)


def _empty_timeline_from_fixture(
    tmp_path: Path,
    project: str,
    media: str,
    filename: str = "drop-empty-timeline.movix.json",
) -> Path:
    """Strip every Track from a real project fixture (``TE-REQ-052A``)."""

    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    target = tmp_path / filename
    with open(_FIXTURES / project, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data["timeline"]["tracks"] = []
    data["timeline"]["av_clip_links"] = []
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _empty_timeline_project(
    tmp_path: Path,
    filename: str = "drop-empty-timeline.movix.json",
    *,
    media: str = "av_sync_preview.mp4",
) -> Path:
    """A real project whose Timeline has zero Tracks (``TE-REQ-052A``)."""

    return _empty_timeline_from_fixture(
        tmp_path,
        "av_sync_preview_project.movix.json",
        media,
        filename,
    )


def _subtitle_only_project(
    tmp_path: Path,
    filename: str = "drop-subtitle-only.movix.json",
    *,
    media: str = "av_sync_preview.mp4",
) -> Path:
    """A project whose only Track is a subtitle Track."""

    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    target = tmp_path / filename
    with open(
        _FIXTURES / "av_sync_preview_project.movix.json",
        "r",
        encoding="utf-8",
    ) as handle:
        data = json.load(handle)
    data["timeline"]["tracks"] = [
        {
            "id": "sub-1",
            "name": "S1",
            "kind": "subtitle",
            "locked": False,
            "sync_locked": True,
            "muted": False,
            "soloed": False,
            "metadata": {},
            "items": [],
        }
    ]
    data["timeline"]["av_clip_links"] = []
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _open(
    window: WorkspaceWindow,
    project_file: Path,
) -> WorkspaceDriver:
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(project_file) is not None
    driver = WorkspaceDriver(window, application=_application())
    driver.process_events()
    return driver


def _application() -> Any:
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _wait_cards(
    driver: WorkspaceDriver,
    predicate: Any,
    *,
    description: str,
) -> None:
    driver.wait_for(predicate, description=description, timeout_ms=15_000)


def test_subtitle_only_timeline_never_offers_an_auto_create_ghost(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A non-empty Timeline must not look like an auto-create canvas."""

    project_file = _subtitle_only_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.canvas_global_point(Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is not True

        media.release_asset_drag(target)
        driver.process_events()
        state = _session(window).observe()
        assert [track.id for track in state.project.timeline.tracks] == ["sub-1"]
        assert state.project.timeline.get_track("sub-1").items == ()
        assert state.editing.history.entry_count == 0
        assert timeline.media_drag_active() is False
    finally:
        _dispose(window, qt_application)


def test_drop_on_empty_timeline_creates_tracks_and_places_at_non_zero_time(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-052A``: an empty Timeline drop creates the Tracks atomically."""

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        assert len(timeline.rendered_tracks()) == 0
        zoom_before = timeline.root._input_envelope().viewport_visual.scale_x

        target = timeline.canvas_global_point(Time.seconds(3))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        projection = timeline.root._render_owner.projection
        assert int(ghost["x"]) == 3 * projection._pixels_per_second
        # The ghost promises the created Tracks; nothing is mutated yet.
        assert "V1" in str(ghost.get("label"))
        assert "A1" in str(ghost.get("label"))
        assert _session(window).observe().editing.history.entry_count == 0
        assert len(_session(window).observe().project.timeline.tracks) == 0

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="empty-Timeline drop committed",
        )
        session = _session(window)
        state = session.observe()
        assert state.editing.history.entry_count == 1
        tracks = state.project.timeline.tracks
        assert [track.kind for track in tracks] == [
            TrackKind.VIDEO,
            TrackKind.AUDIO,
        ]
        assert [track.name for track in tracks] == ["V1", "A1"]
        video_items = tuple(tracks[0].items)
        audio_items = tuple(tracks[1].items)
        assert len(video_items) == 1 and len(audio_items) == 1
        assert video_items[0].timeline_range.start == Time.seconds(3)
        assert audio_items[0].timeline_range.start == Time.seconds(3)
        assert (
            state.project.timeline.find_av_clip_link_for_clip(video_items[0].id)
            is not None
        )
        video_clip_id = video_items[0].id
        assert timeline.root.selected_clip_id == video_clip_id
        assert driver.preview().position() == Time.zero()
        assert (
            timeline.root._input_envelope().viewport_visual.scale_x == zoom_before
        )

        # One Undo removes both the new Clips and the Tracks they required.
        timeline.click_undo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 0,
            description="undo removes the created Tracks and content",
        )
        assert len(session.observe().project.timeline.tracks) == 0
        timeline.click_redo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="redo restores the created Tracks and content",
        )
        redone = session.observe().project.timeline
        assert [track.name for track in redone.tracks] == ["V1", "A1"]
        assert redone.get_track(redone.tracks[0].id).items[0].id == video_clip_id

        # Save/Reopen keeps the created Tracks and the link.
        window._actions["save"].trigger()
        driver.process_events()
        context = ProjectDocumentContext(
            _flavor(),
            str(project_file.resolve()).replace("\\", "/"),
        )
        reopened = target_project_from_v04_bytes(
            project_file.read_bytes(),
            source_context=context,
        )
        assert [track.name for track in reopened.timeline.tracks] == ["V1", "A1"]
        reopened_video = tuple(reopened.timeline.tracks[0].items)
        assert len(reopened_video) == 1
        assert reopened_video[0].timeline_range.start == Time.seconds(3)
        assert (
            reopened.timeline.find_av_clip_link_for_clip(reopened_video[0].id)
            is not None
        )
    finally:
        _dispose(window, qt_application)


def test_drop_linked_av_at_non_zero_time_is_one_atomic_history_entry(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        assert len(timeline.rendered_card_keys()) == 0
        zoom_before = timeline.root._input_envelope().viewport_visual.scale_x

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        projection = timeline.root._render_owner.projection
        assert int(ghost["x"]) == 2 * projection._pixels_per_second
        assert int(ghost["y"]) == 32
        # No intermediate Project, history or real Clip while dragging.
        assert len(_track_items(window, "v1")) == 0
        assert _session(window).observe().editing.history.entry_count == 0

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="linked A/V drop committed",
        )
        session = _session(window)
        state = session.observe()
        assert state.editing.history.entry_count == 1
        video_items = _track_items(window, "v1")
        audio_items = _track_items(window, "a1")
        assert len(video_items) == 1 and len(audio_items) == 1
        video_clip = video_items[0]
        audio_clip = audio_items[0]
        assert video_clip.timeline_range.start == Time.seconds(2)
        assert audio_clip.timeline_range.start == Time.seconds(2)
        assert video_clip.timeline_range == audio_clip.timeline_range
        assert (
            state.project.timeline.find_av_clip_link_for_clip(video_clip.id)
            is not None
        )

        # Ghost and committed geometry use the same exact placement.
        projection = timeline.root._render_owner.projection
        envelope = timeline.root._input_envelope()
        card = next(
            item
            for item in envelope.snapshot.cards
            if item.primary_visual_key
            == projection._resolve_visual_key(video_clip.id)
        )
        assert float(card.geometry.x) == float(ghost["x"])
        assert float(card.geometry.y) == float(ghost["y"])

        # Selection is the new Video primary; playhead and zoom are unchanged.
        assert timeline.root.selected_clip_id == video_clip.id
        assert driver.preview().position() == Time.zero()
        assert (
            timeline.root._input_envelope().viewport_visual.scale_x == zoom_before
        )

        # Undo/Redo
        timeline.click_undo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 0,
            description="undo removes the dropped pair",
        )
        assert session.observe().editing.history.entry_count == 1
        assert len(_track_items(window, "v1")) == 0
        timeline.click_redo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="redo restores the dropped pair",
        )

        # Save/Reopen keeps time and link.
        window._actions["save"].trigger()
        driver.process_events()
        assert session.observe().state.is_dirty is False
        context = ProjectDocumentContext(
            _flavor(),
            str(project_file.resolve()).replace("\\", "/"),
        )
        reopened = target_project_from_v04_bytes(
            project_file.read_bytes(),
            source_context=context,
        )
        reopened_video = tuple(reopened.timeline.get_track("v1").items)
        assert len(reopened_video) == 1
        assert reopened_video[0].timeline_range.start == Time.seconds(2)
        assert (
            reopened.timeline.find_av_clip_link_for_clip(reopened_video[0].id)
            is not None
        )
    finally:
        _dispose(window, qt_application)


def test_drop_video_only_after_explicit_audio_patch_off(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        media.double_click_asset(asset_id)
        driver.process_events()
        source = driver.source_monitor()
        driver.wait_for(
            lambda: source.patch_is_ready(),
            description="source patch ready",
        )
        source.toggle_source_patch("audio")
        driver.process_events()
        assert not source.patch_enabled("audio")

        target = timeline.lane_global_point(0, Time.seconds(1))
        media.drag_asset_to(asset_id, target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="video-only drop committed",
        )
        items = _track_items(window, "v1")
        assert len(items) == 1
        assert items[0].timeline_range.start == Time.seconds(1)
        assert len(_track_items(window, "a1")) == 0
        envelope = timeline.root._input_envelope()
        assert envelope.snapshot.cards[0].companion_role is None
    finally:
        _dispose(window, qt_application)


def test_drop_audio_only_and_audio_primary_companion(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        # Dropping the unique A/V Asset on the audio lane keeps audio as the
        # directly placed component and resolves the video companion through the
        # single target owner.
        audio_target = timeline.lane_global_point(1, Time.seconds(3))
        media.drag_asset_to(asset_id, audio_target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="companion-resolution drop committed",
        )
        assert len(_track_items(window, "a1")) == 1
        assert len(_track_items(window, "v1")) == 1
        assert _track_items(window, "a1")[0].timeline_range.start == Time.seconds(3)
        assert _track_items(window, "v1")[0].timeline_range.start == Time.seconds(3)
        # A linked pair always selects the Video primary (TE-REQ-051).
        assert timeline.root.selected_clip_id == _track_items(window, "v1")[0].id
    finally:
        _dispose(window, qt_application)


def test_drop_collision_is_rejected_without_second_history_entry(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        first = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, first)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="first drop committed",
        )
        assert _session(window).observe().editing.history.entry_count == 1

        # Same placement again: the hover ghost reports the collision and the
        # release leaves Project/history untouched.
        media.drag_asset_over(asset_id, (first,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is False
        media.release_asset_drag(first)
        driver.process_events()
        assert len(timeline.rendered_card_keys()) == 1
        assert _session(window).observe().editing.history.entry_count == 1
        assert len(_track_items(window, "v1")) == 1
    finally:
        _dispose(window, qt_application)


def test_drop_locked_track_is_rejected(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        timeline.toggle_track_lock(0)
        driver.process_events()
        history_before = _session(window).observe().editing.history.entry_count

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is False
        media.release_asset_drag(target)
        driver.process_events()
        assert len(timeline.rendered_card_keys()) == 0
        assert (
            _session(window).observe().editing.history.entry_count
            == history_before
        )
    finally:
        _dispose(window, qt_application)


def test_drop_missing_companion_track_is_blocked(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        # Delete the only audio track through the real track menu: the unique
        # A/V Asset then has no companion target and the whole drop is blocked.
        timeline.delete_track(1)
        driver.process_events()
        history_before = _session(window).observe().editing.history.entry_count

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, target)
        driver.process_events()
        for _ in range(40):
            driver.process_events()
        assert len(timeline.rendered_card_keys()) == 0
        assert (
            _session(window).observe().editing.history.entry_count
            == history_before
        )
        assert len(_track_items(window, "v1")) == 0
    finally:
        _dispose(window, qt_application)


def test_drop_after_zoom_and_scroll_lands_on_exact_time(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        for _ in range(6):
            timeline.click_zoom_in()
        if timeline.root._horizontal_scrollbar.isVisible():
            timeline.scroll_horizontal_steps(5)
        driver.process_events()

        target = timeline.lane_global_point(0, Time.seconds(4))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True and ghost.get("valid") is True
        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="zoomed/scrolled drop committed",
        )
        item = _track_items(window, "v1")[0]
        assert item.timeline_range.start == Time.seconds(4)
        envelope = timeline.root._input_envelope()
        card = envelope.snapshot.cards[0]
        assert float(card.geometry.x) == float(ghost["x"])
    finally:
        _dispose(window, qt_application)


def test_drop_multi_stream_requires_explicit_selection(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _copy_project(
        tmp_path,
        "linked_av_project.movix.json",
        "av_multistream.mp4",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = next(
            projection.asset_id
            for projection in media.root.projections
            if projection.asset_id == "asset-main"
        )

        # No explicit stream selection: the drop never guesses and places nothing.
        target = timeline.lane_global_point(0, Time.seconds(10))
        media.drag_asset_to(asset_id, target)
        driver.process_events()
        for _ in range(20):
            driver.process_events()
        assert len(_track_items(window, "track-v1")) == 3
        assert _session(window).observe().editing.history.entry_count == 0

        # Enable both patches: the audio component is not the loaded Source
        # stream, so the drop stays blocked until the user picks it explicitly.
        media.double_click_asset(asset_id)
        driver.process_events()
        source = driver.source_monitor()
        source.toggle_source_patch("video")
        source.toggle_source_patch("audio")
        driver.process_events()
        driver.wait_for(
            lambda: "stream_ambiguous" in source.patch_blocker_codes(),
            description="multi-stream ambiguity blocker",
        )
        audio_options = source.patch_stream_options("audio")
        assert len(audio_options) >= 2
        source.select_patch_stream("audio", audio_options[0])
        driver.process_events()
        driver.wait_for(
            lambda: source.can_append(),
            description="audio stream explicitly chosen",
        )
        # An explicit frame-aligned In/Out makes the linked range provable.
        for _ in range(5):
            source.step_next_frame()
        source.mark_in()
        for _ in range(5):
            source.step_next_frame()
        source.mark_out()
        driver.process_events()

        before = len(_track_items(window, "track-v1"))
        media.drag_asset_to(asset_id, target)
        _wait_cards(
            driver,
            lambda: len(_track_items(window, "track-v1")) > before,
            description="multi-stream drop committed after explicit choice",
        )
        assert _session(window).observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_drop_explicit_source_range_is_consumed(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        media.double_click_asset(asset_id)
        driver.process_events()
        source = driver.source_monitor()
        driver.wait_for(
            lambda: source.patch_is_ready(),
            description="source patch ready",
        )
        source.step_next_frame()
        source.mark_in()
        source.step_next_frame()
        source.step_next_frame()
        source.mark_out()
        driver.process_events()
        explicit = source.source_range()
        assert explicit is not None and explicit.duration > Time.zero()

        target = timeline.lane_global_point(0, Time.seconds(5))
        media.drag_asset_to(asset_id, target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="explicit-range drop committed",
        )
        item = _track_items(window, "v1")[0]
        assert item.timeline_range.start == Time.seconds(5)
        assert item.timeline_range.duration == explicit.duration
    finally:
        _dispose(window, qt_application)


def test_drop_escape_cancels_without_mutation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        assert timeline.placement_ghost().get("active") is True
        media.cancel_asset_drag()
        driver.process_events()
        assert timeline.placement_ghost() == {}
        assert timeline.media_drag_active() is False
        assert len(timeline.rendered_card_keys()) == 0
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_drop_is_isolated_between_tabs(
    qt_application: object,
    tmp_path: Path,
) -> None:
    first_project = _empty_sequence_project(tmp_path, "tab-a.movix.json")
    second_project = _empty_sequence_project(tmp_path, "tab-b.movix.json")
    window = WorkspaceWindow()
    try:
        driver = _open(window, first_project)
        assert window.open_project(second_project) is not None
        driver.process_events()

        # Active tab B: its own Asset drops into tab B only.
        driver.select_tab(1)
        driver.process_events()
        media_b = driver.media_panel()
        timeline_b = driver.timeline()
        asset_b = media_b.root.projections[0].asset_id
        target_b = timeline_b.lane_global_point(0, Time.seconds(2))
        media_b.drag_asset_to(asset_b, target_b)
        _wait_cards(
            driver,
            lambda: len(timeline_b.rendered_card_keys()) == 1,
            description="tab B drop committed",
        )

        tab_b_state = window.workspace.observe().tabs[1]
        session_b = window._workspace.get_project_session(
            tab_id=tab_b_state.tab_id,
            session_id=tab_b_state.session_id,
        )
        assert len(session_b.observe().project.timeline.get_track("v1").items) == 1
        tab_a_state = window.workspace.observe().tabs[0]
        session_a = window._workspace.get_project_session(
            tab_id=tab_a_state.tab_id,
            session_id=tab_a_state.session_id,
        )
        assert session_a.observe().editing.history.entry_count == 0
        assert len(session_a.observe().project.timeline.get_track("v1").items) == 0
    finally:
        _dispose(window, qt_application)


def test_media_drag_context_rejects_a_different_tab(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        timeline = driver.timeline()
        from movix.app import MediaDragIdentity

        foreign = MediaDragIdentity(
            tab_id="tab-foreign",
            asset_id="sync-asset",
            label="Foreign",
            has_video=True,
            has_audio=True,
            duration=Time.seconds(1),
        )
        assert timeline.root.begin_media_drag(foreign) is False
        assert timeline.media_drag_active() is False
    finally:
        _dispose(window, qt_application)


def test_drop_admission_is_async_and_pending(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        driver.wait_for(
            lambda: len(media.root.projections) == 1,
            description="Media Panel Asset row",
        )

        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[Any, Any]] = []

        def controlled_subscribe(request, callback):  # noqa: ANN001
            def delayed(delivery):
                held.append((callback, delivery))

            return original(request, delayed)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        target = timeline.lane_global_point(0, Time.seconds(2))
        started = time.monotonic()
        media.drag_asset_to(asset_id, target)
        driver.process_events()
        elapsed = time.monotonic() - started
        assert elapsed < 3.0, f"drop blocked the GUI for {elapsed:.2f}s"
        runtime = window._tabs_by_id[
            window.workspace.observe().tabs[0].tab_id
        ].source_runtime
        assert runtime.drop_admission_is_pending() is True
        assert len(timeline.rendered_card_keys()) == 0
        driver.wait_for(
            lambda: bool(held),
            description="drop fresh admission probe delivered",
        )

        # Release the real owner delivery: the continuation commits exactly once.
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="drop committed after admission",
        )
        assert runtime.drop_admission_is_pending() is False
        assert _session(window).observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_drop_admission_cancelled_by_tab_switch_places_nothing(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_project = _empty_sequence_project(tmp_path, "cancel-a.movix.json")
    second_project = _empty_sequence_project(tmp_path, "cancel-b.movix.json")
    window = WorkspaceWindow()
    try:
        driver = _open(window, first_project)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        driver.wait_for(
            lambda: len(media.root.projections) == 1,
            description="Media Panel Asset row",
        )

        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[Any, Any]] = []

        def controlled_subscribe(request, callback):  # noqa: ANN001
            def delayed(delivery):
                held.append((callback, delivery))

            return original(request, delayed)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, target)
        driver.process_events()
        driver.wait_for(
            lambda: bool(held),
            description="drop probe delivered while pending",
        )

        assert window.open_project(second_project) is not None
        driver.process_events()
        driver.select_tab(1)
        driver.process_events()

        # Release the cancelled delivery: it must not touch Project/history.
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.process_events()

        tab_a = window.workspace.observe().tabs[0]
        session_a = window._workspace.get_project_session(
            tab_id=tab_a.tab_id,
            session_id=tab_a.session_id,
        )
        assert session_a.observe().editing.history.entry_count == 0
        assert len(session_a.observe().project.timeline.get_track("v1").items) == 0
    finally:
        _dispose(window, qt_application)


def test_drop_through_embedded_quick_window_boundary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Cross the Widgets/Qt Quick native boundary with the held pointer.

    On Windows the pointer that is held from the Media Panel is received by the
    Timeline's embedded Qt Quick native child window, not by the Media list.
    The drag must still show the ghost and commit exactly once from those
    events, so this drives the press/threshold move at the top-level window and
    the crossing move plus release at the embedded window.
    """

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.media_drag_active() is True
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        projection = timeline.root._render_owner.projection
        assert int(ghost["x"]) == 2 * projection._pixels_per_second
        assert len(_track_items(window, "v1")) == 0
        assert _session(window).observe().editing.history.entry_count == 0

        driver.release_media_drag_at(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="cross-native-window drop committed",
        )
        # The embedded-window release is the only release for this gesture, so
        # the commit is a single atomic history entry.
        assert _session(window).observe().editing.history.entry_count == 1
        video_items = _track_items(window, "v1")
        audio_items = _track_items(window, "a1")
        assert len(video_items) == 1 and len(audio_items) == 1
        assert video_items[0].timeline_range.start == Time.seconds(2)
        assert audio_items[0].timeline_range == video_items[0].timeline_range
        assert timeline.root.selected_clip_id == video_items[0].id
    finally:
        _dispose(window, qt_application)


def test_cross_native_window_drag_leave_and_escape_are_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A Timeline leave hides the ghost; Escape cancels without any mutation."""

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        target = timeline.lane_global_point(0, Time.seconds(2))

        # Leaving the Timeline surface hides the ghost but keeps the drag armed.
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.placement_ghost().get("active") is True
        timeline.send_media_drag_leave()
        assert timeline.placement_ghost() == {}
        assert timeline.media_drag_active() is True
        assert len(_track_items(window, "v1")) == 0

        # Escape delivered to the embedded window cancels the whole drag.
        timeline.cancel_media_drag_with_escape()
        assert timeline.media_drag_active() is False
        assert timeline.placement_ghost() == {}
        assert len(timeline.rendered_card_keys()) == 0
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_cross_native_window_release_outside_timeline_places_nothing(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A release outside the Timeline after crossing cancels with no mutation."""

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        target = timeline.lane_global_point(0, Time.seconds(2))

        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.placement_ghost().get("active") is True
        outside = media.card_global_center(asset_id)
        driver.release_media_drag_at(outside)
        driver.process_events()
        assert timeline.media_drag_active() is False
        assert timeline.placement_ghost() == {}
        assert len(timeline.rendered_card_keys()) == 0
        assert len(_track_items(window, "v1")) == 0
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def _video_only_asset_project(
    tmp_path: Path,
    filename: str = "drop-video-only.movix.json",
) -> Path:
    """Empty-sequence project whose only Asset has no confirmed audio stream."""

    shutil.copy2(
        (_FIXTURES / "av_sync_preview.mp4").resolve(),
        tmp_path / "av_sync_preview.mp4",
    )
    data = json.loads(
        (_FIXTURES / "av_sync_preview_project.movix.json").read_text("utf-8")
    )
    for track in data["timeline"]["tracks"]:
        track["items"] = []
    data["timeline"]["av_clip_links"] = []
    for asset in data["assets"]:
        audio_ids = {
            stream["id"]
            for stream in asset["streams"]
            if stream["kind"] == "audio"
        }
        asset["streams"] = [
            stream for stream in asset["streams"] if stream["kind"] != "audio"
        ]
        asset["confirmed_stream_ids"] = [
            stream_id
            for stream_id in asset["confirmed_stream_ids"]
            if stream_id not in audio_ids
        ]
    target = tmp_path / filename
    target.write_text(json.dumps(data), encoding="utf-8")
    return target


def test_rejected_drop_reports_structured_blocker_and_recovery(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A rejected drop release explains the blocking object and its recovery.

    ``TE-REQ-051``/``TE-SC-022`` and Workspace Lifecycle §28.10 require the
    existing structured blocker and recovery action, so the red hover ghost is
    not the only feedback. The collision case runs through the embedded native
    window release; the locked case through the Media list release.
    """

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        source = driver.source_monitor()
        asset_id = media.root.projections[0].asset_id

        # Establish one Clip, then drop again onto the occupied interval.
        first = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, first)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="first drop committed",
        )
        history_before = _session(window).observe().editing.history.entry_count

        driver.drag_media_asset_over_timeline(asset_id, first)
        assert timeline.placement_ghost().get("valid") is False
        driver.release_media_drag_at(first)
        driver.process_events()
        collision_hint = source.patch_hint_text()
        assert "overlap" in collision_hint.lower()
        assert "blank" in collision_hint.lower()
        assert _session(window).observe().editing.history.entry_count == history_before

        # A locked target lane reports the locked blocker plus its recovery.
        timeline.toggle_track_lock(0)
        driver.process_events()
        history_after_lock = (
            _session(window).observe().editing.history.entry_count
        )
        locked_target = timeline.lane_global_point(0, Time.seconds(5))
        media.drag_asset_over(asset_id, (locked_target,))
        assert timeline.placement_ghost().get("valid") is False
        media.release_asset_drag(locked_target)
        driver.process_events()
        locked_hint = source.patch_hint_text()
        assert "locked" in locked_hint.lower()
        assert "unlock" in locked_hint.lower()
        assert (
            _session(window).observe().editing.history.entry_count
            == history_after_lock
        )
    finally:
        _dispose(window, qt_application)


def test_drop_on_incompatible_lane_reports_blocker(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Dropping a video-only Asset on an audio lane explains the mismatch."""

    project_file = _video_only_asset_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        source = driver.source_monitor()
        asset_id = media.root.projections[0].asset_id

        audio_lane = timeline.lane_global_point(1, Time.seconds(2))
        media.drag_asset_over(asset_id, (audio_lane,))
        assert timeline.placement_ghost().get("valid") is False
        media.release_asset_drag(audio_lane)
        driver.process_events()
        hint = source.patch_hint_text()
        assert "no component for this track type" in hint.lower()
        assert "compatible video or audio track" in hint.lower()
        assert len(timeline.rendered_card_keys()) == 0
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


class _DropDiagnosticsTerminal:
    def __init__(self) -> None:
        self.projections: list[bytes] = []

    def _bind_runtime(self) -> None:
        return None

    def _write_debug_projection(self, projection: bytes) -> None:
        self.projections.append(projection)


def _drop_rows(terminal: _DropDiagnosticsTerminal) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for projection in terminal.projections:
        for line in projection.decode("ascii").splitlines():
            if not line.startswith("media-drop "):
                continue
            fields = {}
            for token in line.split(" ")[1:]:
                key, _, value = token.partition("=")
                fields[key] = value
            rows.append(fields)
    return rows


def _open_with_drop_diagnostics(
    window: WorkspaceWindow,
    project_file: Path,
    terminal: _DropDiagnosticsTerminal,
) -> WorkspaceDriver:
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(project_file) is not None
    driver = WorkspaceDriver(window, application=_application())
    driver.process_events()
    return driver


def _diagnostics_runtime(terminal: _DropDiagnosticsTerminal) -> Any:
    from movix.app import _local_diagnostics as diagnostics_module

    return diagnostics_module.create_local_diagnostics_runtime(
        _terminal_capability=terminal
    )


def test_media_drop_diagnostics_trace_success_changes_nothing(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """One drop emits one bounded stage trace and still commits once."""

    project_file = _empty_sequence_project(tmp_path)
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="diagnosed drop committed",
        )
        assert _session(window).observe().editing.history.entry_count == 1
        assert len(_track_items(window, "v1")) == 1

        rows = _drop_rows(terminal)
        assert [row["code"] for row in rows] == [
            "media_drop_pressed",
            "media_drop_threshold_crossed",
            "media_drop_placement_valid",
            "media_drop_released",
            "media_drop_admission_pending",
            "media_drop_admission_accepted",
            "media_drop_committed",
        ]
        assert len({row["gesture"] for row in rows}) == 1
        assert rows[2]["asset"] == asset_id
        assert rows[2]["track"] == "v1"
        assert rows[2]["at"] == "50/25"
        assert rows[0]["late_discarded"] == "false"
        file_text = runtime.active_log_path.read_text(encoding="ascii")
        assert "gesture=" in file_text
        assert "Asset-" in file_text
        assert "Media drop diagnostics" in runtime._product_snapshot().errors[0]
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_media_drop_diagnostics_records_blocked_placement_and_release(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A locked lane records the exact blocker and leaves the Project alone."""

    project_file = _empty_sequence_project(tmp_path)
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        timeline.toggle_track_lock(0)
        driver.process_events()
        history_before = _session(window).observe().editing.history.entry_count

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        assert timeline.placement_ghost().get("valid") is False
        media.release_asset_drag(target)
        driver.process_events()

        assert len(timeline.rendered_card_keys()) == 0
        assert (
            _session(window).observe().editing.history.entry_count
            == history_before
        )
        rows = _drop_rows(terminal)
        codes = [row["code"] for row in rows]
        assert "media_drop_threshold_crossed" in codes
        assert "media_drop_placement_blocked" in codes
        assert "media_drop_release_blocked" in codes
        assert "media_drop_committed" not in codes
        blocked = next(
            row for row in rows if row["code"] == "media_drop_placement_blocked"
        )
        released = next(
            row for row in rows if row["code"] == "media_drop_release_blocked"
        )
        assert blocked["reason"] == "target_locked"
        assert released["reason"] == "target_locked"
        assert blocked["track"] == "v1"
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_media_drop_diagnostics_records_escape_cancel(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Escape records one structured cancel and changes nothing."""

    project_file = _empty_sequence_project(tmp_path)
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        assert timeline.media_drag_active() is True
        timeline.cancel_media_drag_with_escape()
        driver.process_events()
        assert timeline.media_drag_active() is False
        assert len(timeline.rendered_card_keys()) == 0
        assert _session(window).observe().editing.history.entry_count == 0

        rows = _drop_rows(terminal)
        cancel = [row for row in rows if row["code"] == "media_drop_cancelled"]
        assert len(cancel) == 1
        assert cancel[0]["reason"] == "escape"
        assert cancel[0]["lifecycle"] == "cancelled"
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_media_drop_diagnostics_records_async_admission_failure(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A blocked fresh admission records the structured reason, not a commit."""

    project_file = _empty_sequence_project(tmp_path)
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        timeline.delete_track(1)
        driver.process_events()
        history_before = _session(window).observe().editing.history.entry_count

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, target)
        driver.wait_for(
            lambda: any(
                row["code"] == "media_drop_admission_failed"
                for row in _drop_rows(terminal)
            ),
            description="drop admission failure recorded",
            timeout_ms=20_000,
        )
        assert len(timeline.rendered_card_keys()) == 0
        assert (
            _session(window).observe().editing.history.entry_count
            == history_before
        )

        rows = _drop_rows(terminal)
        codes = [row["code"] for row in rows]
        assert "media_drop_admission_pending" in codes
        assert "media_drop_admission_failed" in codes
        assert "media_drop_committed" not in codes
        failed = next(
            row for row in rows if row["code"] == "media_drop_admission_failed"
        )
        assert failed["reason"] != "-"
        assert failed["phase"] == "admission"
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_media_drop_diagnostics_records_native_window_release_outside(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A release outside the Timeline is recorded as release_outside, not a drop."""

    project_file = _empty_sequence_project(tmp_path)
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.media_drag_active() is True
        outside = media.card_global_center(asset_id)
        driver.release_media_drag_at(outside)
        driver.process_events()
        assert timeline.media_drag_active() is False
        assert len(timeline.rendered_card_keys()) == 0
        assert _session(window).observe().editing.history.entry_count == 0

        rows = _drop_rows(terminal)
        cancel = [row for row in rows if row["code"] == "media_drop_cancelled"]
        assert len(cancel) == 1
        assert cancel[0]["reason"] == "release_outside"
        assert cancel[0]["lifecycle"] == "cancelled"
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_drop_on_empty_timeline_creates_only_the_video_track_for_a_video_asset(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_timeline_from_fixture(
        tmp_path,
        "preview_project.movix.json",
        "preview_25fps.mp4",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        assert len(timeline.rendered_tracks()) == 0

        target = timeline.canvas_global_point(Time.seconds(1))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert "V1" in str(ghost.get("label"))
        assert "A1" not in str(ghost.get("label"))

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="empty-Timeline video-only drop committed",
        )
        tracks = _session(window).observe().project.timeline.tracks
        assert [track.kind for track in tracks] == [TrackKind.VIDEO]
        assert len(tracks[0].items) == 1
        assert tracks[0].items[0].timeline_range.start == Time.seconds(1)
    finally:
        _dispose(window, qt_application)


def test_drop_on_empty_timeline_creates_only_the_audio_track_for_an_audio_asset(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_timeline_from_fixture(
        tmp_path,
        "audio_only_project.movix.json",
        "av_sync_preview.mp4",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.canvas_global_point(Time.seconds(4))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert "A1" in str(ghost.get("label"))
        assert "V1" not in str(ghost.get("label"))

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="empty-Timeline audio-only drop committed",
        )
        tracks = _session(window).observe().project.timeline.tracks
        assert [track.kind for track in tracks] == [TrackKind.AUDIO]
        assert tracks[0].items[0].timeline_range.start == Time.seconds(4)
    finally:
        _dispose(window, qt_application)


def test_drop_on_empty_timeline_time_ruler_creates_nothing(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        # Above the canvas, on the time ruler: never an accepted drop region.
        target = timeline.canvas_global_point(Time.seconds(1), lane_offset=-8)
        media.drag_asset_over(asset_id, (target,))
        assert timeline.placement_ghost() == {}
        media.release_asset_drag(target)
        driver.process_events()
        assert tuple(_session(window).observe().project.timeline.tracks) == ()
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_second_drop_reuses_existing_tracks_without_creating_more(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_timeline_from_fixture(
        tmp_path,
        "preview_project.movix.json",
        "preview_25fps.mp4",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        first = timeline.canvas_global_point(Time.seconds(1))
        media.drag_asset_to(asset_id, first)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="first empty-Timeline drop committed",
        )
        tracks = _session(window).observe().project.timeline.tracks
        assert [track.name for track in tracks] == ["V1"]
        first_end = tracks[0].items[0].timeline_range.end

        # The second drop targets the now-visible Track, never auto-creates again.
        second_time = first_end + Time.seconds(1)
        second = timeline.lane_global_point(0, second_time)
        media.drag_asset_over(asset_id, (second,))
        second_ghost = timeline.placement_ghost()
        assert second_ghost.get("valid") is True, second_ghost
        media.release_asset_drag(second)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 2,
            description="second drop committed onto the existing Track",
        )
        state = _session(window).observe()
        assert state.editing.history.entry_count == 2
        tracks = state.project.timeline.tracks
        assert [track.name for track in tracks] == ["V1"]
        assert len(tracks[0].items) == 2
    finally:
        _dispose(window, qt_application)


def test_pending_empty_timeline_drop_is_rejected_when_a_track_is_added(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A frozen empty-Timeline plan never lands on a Track added meanwhile."""

    from movix.app import (
        AddTrackCommandPayload,
        CommandId,
        CommandResultStatus,
        WorkspaceCommandInvocation,
    )

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        driver.wait_for(
            lambda: len(media.root.projections) == 1,
            description="Media Panel Asset row",
        )

        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[Any, Any]] = []

        def controlled_subscribe(request, callback):  # noqa: ANN001
            def delayed(delivery):
                held.append((callback, delivery))

            return original(request, delayed)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        target = timeline.canvas_global_point(Time.seconds(2))
        media.drag_asset_to(asset_id, target)
        driver.process_events()
        runtime = window._tabs_by_id[
            window.workspace.observe().tabs[0].tab_id
        ].source_runtime
        assert runtime.drop_admission_is_pending() is True
        driver.wait_for(
            lambda: bool(held),
            description="empty-Timeline drop probe delivered while pending",
        )

        # A real Router track addition advances the Project revision.
        snapshot = window._command_router.snapshot()
        invocation_target = snapshot.current_target
        assert invocation_target is not None
        added = window._command_router.dispatch(
            WorkspaceCommandInvocation(
                "add-track-while-pending",
                CommandId.EDIT_ADD_TRACK,
                snapshot.workspace_revision,
                target=invocation_target,
                payload=AddTrackCommandPayload(kind=TrackKind.VIDEO, name="V1"),
            )
        )
        assert added.status is CommandResultStatus.EXECUTED

        # The late fresh delivery must be rejected as stale, not re-targeted.
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.process_events()

        state = _session(window).observe()
        assert state.editing.history.entry_count == 1
        tracks = state.project.timeline.tracks
        assert [track.name for track in tracks] == ["V1"]
        assert len(tracks[0].items) == 0
        assert len(timeline.rendered_card_keys()) == 0
    finally:
        _dispose(window, qt_application)


def test_empty_timeline_ghost_and_commit_use_the_explicit_source_range(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The empty-canvas ghost width must match the committed source range."""

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        media.double_click_asset(asset_id)
        driver.process_events()
        source = driver.source_monitor()
        for _ in range(3):
            source.step_next_frame()
        source.mark_in()
        for _ in range(3):
            source.step_next_frame()
        source.mark_out()
        driver.process_events()
        explicit = source.source_range()
        assert explicit is not None and explicit.duration > Time.zero()

        target = timeline.canvas_global_point(Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True, ghost
        projection = timeline.root._render_owner.projection
        expected_width = max(
            24.0,
            float(explicit.duration.to_fraction())
            * projection._pixels_per_second,
        )
        assert float(ghost["width"]) == expected_width

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="explicit-range empty-Timeline drop committed",
        )
        tracks = _session(window).observe().project.timeline.tracks
        assert [track.name for track in tracks] == ["V1", "A1"]
        assert tracks[0].items[0].timeline_range.duration == explicit.duration
        assert tracks[1].items[0].timeline_range.duration == explicit.duration
    finally:
        _dispose(window, qt_application)


def test_empty_timeline_unprovable_range_shows_an_invalid_ghost(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A drop whose source range cannot be proven never shows a legal ghost."""

    project_file = _empty_timeline_from_fixture(
        tmp_path,
        "linked_av_project.movix.json",
        "av_multistream.mp4",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = next(
            projection.asset_id
            for projection in media.root.projections
            if projection.asset_id == "asset-main"
        )

        target = timeline.canvas_global_point(Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is False

        media.release_asset_drag(target)
        driver.process_events()
        assert tuple(_session(window).observe().project.timeline.tracks) == ()
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)
