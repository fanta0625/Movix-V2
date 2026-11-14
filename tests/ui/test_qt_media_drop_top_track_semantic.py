"""``TE-REQ-156``/``TE-REQ-157``: the reserved band above the video band

The Timeline keeps a visible drop band above its video band. Dragging a
video-bearing Media Panel Asset onto it creates one new video sub-Track as the
topmost video lane plus its Clip in a single transaction, while the main Media
identity, the audio band and the existing Track order of the other lanes stay
untouched. Every assertion below drives the real Workspace controls through the
semantic driver; nothing writes Project state directly.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from movix.core import (
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
    TrackKind,
)
from movix.core._project_codec import project_from_bytes
from movix.ui.qt import WorkspaceWindow

from tests.ui.test_qt_media_panel_drop_semantic import (
    _asset_id_named,
    _dispose,
    _main_track_project,
    _multi_track_project,
    _open,
    _session,
)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _track_ids(window: WorkspaceWindow) -> tuple[str, ...]:
    timeline = _session(window).observe().project.timeline
    return tuple(track.id for track in timeline.tracks)


def _track(window: WorkspaceWindow, track_id: str) -> Any:
    return _session(window).observe().project.timeline.get_track(track_id)


def _main_track_id(window: WorkspaceWindow) -> str | None:
    return _session(window).observe().project.sequence.main_media_track_id


def _created_track_id(
    window: WorkspaceWindow,
    before: tuple[str, ...],
) -> str:
    created = [
        track_id for track_id in _track_ids(window) if track_id not in before
    ]
    assert len(created) == 1
    return created[0]


def _lane_of(timeline: Any, track_id: str) -> Any:
    projection = timeline.root._render_owner.projection
    return next(
        track
        for track in timeline.rendered_tracks()
        if projection._resolve_track_target(track.visual_key).track_id
        == track_id
    )


def test_band_sits_above_the_video_band_and_creates_a_top_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Main Track only: the band shows above it and creates a new top lane."""

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)
        tracks_before = _track_ids(window)
        assert tracks_before == ("v1", "a1")
        assert _main_track_id(window) == "v1"
        zoom_before = timeline.viewport_scale()

        # The band owns real presentation space directly above the first lane
        # and carries its own visible hint, so the user never has to create an
        # empty Track or look for leftover canvas first.
        band = timeline.new_track_band()
        assert band is not None
        rendered = timeline.rendered_tracks()
        assert float(band.y) + float(band.height) == float(
            rendered[0].geometry.y
        )
        geometry = timeline.new_track_band_geometry()
        assert geometry["visible"] is True
        assert geometry["inViewport"] is True
        # The rendered strip ends exactly where the first video lane starts.
        assert geometry["y"] + geometry["height"] == float(
            rendered[0].geometry.y
        )
        assert geometry["height"] == float(band.height)
        assert geometry["dragOver"] is False
        assert timeline.new_track_band_hint_visible() is True
        assert timeline.new_track_band_hint_text() != ""

        target = timeline.new_track_band_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        assert ghost.get("newTrack") is True
        assert ghost.get("videoBandTop") is True
        assert ghost.get("emptyTimeline") is False
        # The ghost marks the exact display slot the created lane will occupy.
        assert float(ghost["y"]) == float(rendered[0].geometry.y)
        assert int(ghost["x"]) == 2 * timeline.pixels_per_second()
        hovered_geometry = timeline.new_track_band_geometry()
        assert hovered_geometry["dragOver"] is True
        assert hovered_geometry["dragAccepted"] is True
        # Hovering reserves nothing: no Track, no Clip, no history entry.
        hovered = session.observe()
        assert hovered.editing.history.entry_count == 0
        assert _track_ids(window) == tracks_before
        assert _track(window, "a1").items == ()

        driver.release_media_drag_at(target)
        driver.wait_for(
            lambda: len(_track_ids(window)) == 3,
            description="top video band drop created one new Track",
        )
        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert _main_track_id(window) == "v1"
        created_id = _created_track_id(window, tracks_before)
        created = state.project.timeline.get_track(created_id)
        assert created.kind is TrackKind.MEDIA
        assert len(created.items) == 1
        clip = created.items[0]
        assert clip.timeline_range.start == Time.seconds(2)
        assert [element.kind.value for element in clip.elements] == ["video"]
        # The new Track is a real Track order change: it sits in front of the
        # existing video band, so it also displays as the topmost video lane.
        # The main identity and the audio lane keep their own positions.
        assert _track_ids(window) == ("v1", created_id, "a1")
        assert timeline.visible_track_ids() == (created_id, "v1", "a1")
        assert timeline.root.selected_clip_id == clip.id
        # A created sub-Track keeps the session-only magnetic default off.
        assert timeline.root.magnetic_track_enabled(created_id) is False
        assert timeline.root.magnetic_track_enabled("v1") is True
        assert timeline.viewport_scale() == zoom_before
        assert timeline.placement_ghost() == {}
        # The band survives the commit, so the entry stays discoverable.
        assert timeline.new_track_band_geometry()["visible"] is True
        assert timeline.new_track_band_geometry()["dragOver"] is False

        # One Undo removes the Clip and the Track it required; Redo restores the
        # exact identity and order.
        timeline.click_undo()
        driver.wait_for(
            lambda: _track_ids(window) == tracks_before,
            description="undo removed the created Track",
        )
        assert _main_track_id(window) == "v1"
        timeline.click_redo()
        driver.wait_for(
            lambda: len(_track_ids(window)) == 3,
            description="redo restored the created Track",
        )
        assert _track_ids(window) == ("v1", created_id, "a1")
        assert _track(window, created_id).items[0].id == clip.id

        # Save/Reopen keeps the Clip, the Track order and the main identity.
        window._actions["save"].trigger()
        driver.process_events()
        reopened = project_from_bytes(
            project_file.read_bytes(),
            source_context=ProjectDocumentContext(
                _flavor(),
                str(project_file.resolve()).replace("\\", "/"),
            ),
        )
        assert [track.id for track in reopened.timeline.tracks] == [
            "v1",
            created_id,
            "a1",
        ]
        assert reopened.sequence.main_media_track_id == "v1"
        assert (
            reopened.timeline.get_track(created_id)
            .items[0]
            .timeline_range.start
            == Time.seconds(2)
        )
    finally:
        _dispose(window, qt_application)


def test_second_band_drop_creates_another_top_most_video_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Repeated band drops never reuse the Track the previous drop created."""

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        tracks_before = _track_ids(window)

        first = timeline.new_track_band_global_point(Time.seconds(1))
        driver.drag_media_asset_over_timeline(asset_id, first)
        driver.release_media_drag_at(first)
        driver.wait_for(
            lambda: len(_track_ids(window)) == 3,
            description="first band drop committed",
        )
        first_id = _created_track_id(window, tracks_before)
        assert timeline.visible_track_ids()[0] == first_id

        second = timeline.new_track_band_global_point(Time.seconds(4))
        driver.drag_media_asset_over_timeline(asset_id, second)
        ghost = timeline.placement_ghost()
        # The ghost keeps promising the very top slot of the video band.
        assert float(ghost["y"]) == float(
            timeline.rendered_tracks()[0].geometry.y
        )
        driver.release_media_drag_at(second)
        driver.wait_for(
            lambda: len(_track_ids(window)) == 4,
            description="second band drop committed",
        )
        created = [
            track_id
            for track_id in _track_ids(window)
            if track_id not in (*tracks_before, first_id)
        ]
        assert len(created) == 1
        second_id = created[0]
        # Both drops keep their own identity. ``timeline.tracks`` is the
        # bottom-to-top layer order, so the newest Track owns the highest video
        # index and therefore also the topmost displayed video lane; the main
        # identity never changes hands.
        assert _track_ids(window) == ("v1", first_id, second_id, "a1")
        assert timeline.visible_track_ids() == (
            second_id,
            first_id,
            "v1",
            "a1",
        )
        assert _track(window, first_id).items[0].timeline_range.start == (
            Time.seconds(1)
        )
        assert _track(window, second_id).items[0].timeline_range.start == (
            Time.seconds(4)
        )
        assert _main_track_id(window) == "v1"
        assert _track(window, "v1").items

        # The bottom-canvas new-Track entry still appends to the canonical layer
        # order (``TE-REQ-116``), so its video ghost now marks the same first
        # video lane the appended Track will really occupy; hovering still
        # writes nothing, and Escape leaves the Project unchanged.
        canvas = timeline.new_track_canvas_global_point(Time.seconds(6))
        driver.drag_media_asset_over_timeline(asset_id, canvas)
        canvas_ghost = timeline.placement_ghost()
        assert canvas_ghost.get("newTrack") is True
        assert canvas_ghost.get("videoBandTop") is False
        assert float(canvas_ghost["y"]) == float(
            timeline.rendered_tracks()[0].geometry.y
        )
        timeline.cancel_media_drag_with_escape()
        driver.process_events()
        assert timeline.media_drag_active() is False
        assert timeline.placement_ghost() == {}
        assert _track_ids(window) == ("v1", first_id, second_id, "a1")
    finally:
        _dispose(window, qt_application)


def test_band_linked_av_drop_keeps_one_composite_clip(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A/V material keeps both Elements on the created Track; no companion."""

    project_file = _main_track_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Flash and tone markers")
        tracks_before = _track_ids(window)
        main_items_before = tuple(_track(window, "v1").items)

        target = timeline.new_track_band_global_point(Time.seconds(3))
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.placement_ghost().get("videoBandTop") is True
        driver.release_media_drag_at(target)
        driver.wait_for(
            lambda: len(_track_ids(window)) == len(tracks_before) + 1,
            description="A/V band drop created one Track",
        )
        created_id = _created_track_id(window, tracks_before)
        created = _track(window, created_id)
        assert len(created.items) == 1
        clip = created.items[0]
        assert [element.kind.value for element in clip.elements] == [
            "video",
            "audio",
        ]
        # Both Elements share the placement window, so the pair stays in sync.
        assert len({element.clip_range for element in clip.elements}) == 1
        assert clip.timeline_range.start == Time.seconds(3)
        # The main Track content is untouched and the audio band gained nothing.
        assert tuple(_track(window, "v1").items) == main_items_before
        assert _track(window, "a1").items == ()
        assert _session(window).observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_band_rejects_audio_only_material_with_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Pure audio keeps the existing audio rules; the video band refuses it."""

    project_file = _main_track_project(tmp_path, add_audio_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Audio only")
        tracks_before = _track_ids(window)
        session = _session(window)

        target = timeline.new_track_band_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is False
        assert ghost.get("blockerCode") == "drop_target_incompatible"
        geometry = timeline.new_track_band_geometry()
        assert geometry["dragOver"] is True
        assert geometry["dragAccepted"] is False

        driver.release_media_drag_at(target)
        driver.process_events()
        assert session.observe().editing.history.entry_count == 0
        assert _track_ids(window) == tracks_before
        assert timeline.media_drag_active() is False

        # Escape while hovering the band is equally free of side effects.
        start = timeline.new_track_band_global_point(Time.seconds(5))
        driver.drag_media_asset_over_timeline(asset_id, start)
        timeline.cancel_media_drag_with_escape()
        driver.process_events()
        assert session.observe().editing.history.entry_count == 0
        assert _track_ids(window) == tracks_before
        assert timeline.placement_ghost() == {}
    finally:
        _dispose(window, qt_application)


def test_band_stays_reachable_after_scroll_and_zoom(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A tall Track stack scrolls the band away and it stays reachable."""

    tracks = tuple(
        (f"v{index}", f"V{index}", "video", False) for index in range(1, 13)
    )
    project_file = _multi_track_project(tmp_path, tracks, video_only=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        timeline.zoom_in_until_scale_at_least(2.0)
        zoom_before = timeline.viewport_scale()
        tracks_before = _track_ids(window)
        main_before = _main_track_id(window)

        layout = timeline.root._scrollbar_layout
        assert layout is not None
        assert float(layout.vertical_max_offset) > 0.0
        timeline.drag_vertical_scrollbar(10_000.0)
        driver.process_events()
        assert timeline.root._input_envelope().viewport.offset_y > 0
        assert timeline.new_track_band_geometry()["inViewport"] is False
        assert timeline.new_track_band_geometry()["visible"] is True

        # Scrolling back to the top reaches the band again: its entry never
        # disappears from the presentation itself.
        timeline.drag_vertical_scrollbar(-10_000.0)
        driver.process_events()
        assert timeline.root._input_envelope().viewport.offset_y == 0
        assert timeline.new_track_band_geometry()["inViewport"] is True

        target = timeline.new_track_band_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert ghost.get("videoBandTop") is True
        promised_y = float(ghost["y"])
        driver.release_media_drag_at(target)
        driver.wait_for(
            lambda: len(_track_ids(window)) == len(tracks_before) + 1,
            description="band drop under zoom and scroll committed",
        )
        created_id = _created_track_id(window, tracks_before)
        # The committed lane is exactly where the ghost promised it, and the
        # created lane is the topmost video lane.
        assert float(_lane_of(timeline, created_id).geometry.y) == promised_y
        assert timeline.visible_track_ids()[0] == created_id
        assert timeline.viewport_scale() == zoom_before
        assert _main_track_id(window) == main_before
    finally:
        _dispose(window, qt_application)


def test_band_release_on_an_existing_lane_never_creates_a_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Moving from the band onto a real lane restores the normal lane drop."""

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        tracks_before = _track_ids(window)
        main_items_before = len(_track(window, "v1").items)

        over_band = timeline.new_track_band_global_point(Time.seconds(1))
        driver.drag_media_asset_over_timeline(asset_id, over_band)
        assert timeline.placement_ghost().get("videoBandTop") is True
        lane = timeline.lane_global_point(0, Time.seconds(6))
        driver.move_media_drag_over_timeline(lane)
        ghost = timeline.placement_ghost()
        assert ghost.get("newTrack") is False
        assert ghost.get("videoBandTop") is False
        assert ghost.get("valid") is True
        driver.release_media_drag_at(lane)
        driver.wait_for(
            lambda: len(_track(window, "v1").items) == main_items_before + 1,
            description="lane drop appended the Clip on the main Track",
        )
        assert _track_ids(window) == tracks_before
        assert timeline.media_drag_active() is False
    finally:
        _dispose(window, qt_application)


def test_deleting_the_last_clip_of_a_band_track_removes_that_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The created Track follows the existing auto-cleanup rule when emptied."""

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        tracks_before = _track_ids(window)

        target = timeline.new_track_band_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        driver.release_media_drag_at(target)
        driver.wait_for(
            lambda: len(_track_ids(window)) == 3,
            description="band drop committed",
        )
        created_id = _created_track_id(window, tracks_before)
        assert timeline.root.selected_clip_id == (
            _track(window, created_id).items[0].id
        )

        timeline.press_delete_key()
        driver.wait_for(
            lambda: _track_ids(window) == tracks_before,
            description="emptied created Track was removed in the same entry",
        )
        assert _main_track_id(window) == "v1"
        assert _track(window, "v1").items
        timeline.click_undo()
        driver.wait_for(
            lambda: len(_track_ids(window)) == 3,
            description="undo restored the Clip and its Track",
        )
        assert _track_ids(window) == ("v1", created_id, "a1")
    finally:
        _dispose(window, qt_application)


def test_band_pending_track_change_rejects_the_stale_plan(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Project change while admission is pending leaves no Track or Clip."""

    from movix.app import (
        AddTrackCommandPayload,
        CommandId as AppCommandId,
        CommandResultStatus,
        WorkspaceCommandInvocation,
    )

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)
        tracks_before = _track_ids(window)

        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[Any, Any]] = []

        def controlled_subscribe(request, callback):  # noqa: ANN001
            def delayed(delivery):
                held.append((callback, delivery))

            return original(request, delayed)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        target = timeline.new_track_band_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        driver.release_media_drag_at(target)
        driver.process_events()
        runtime = window._tabs_by_id[
            window.workspace.observe().tabs[0].tab_id
        ].source_runtime
        assert runtime.drop_admission_is_pending() is True
        driver.wait_for(
            lambda: bool(held),
            description="band drop probe delivered while pending",
        )

        snapshot = window._command_router.snapshot()
        invocation_target = snapshot.current_target
        assert invocation_target is not None
        added = window._command_router.dispatch(
            WorkspaceCommandInvocation(
                "add-track-while-band-drop-pending",
                AppCommandId.EDIT_ADD_TRACK,
                snapshot.workspace_revision,
                target=invocation_target,
                payload=AddTrackCommandPayload(kind=TrackKind.MEDIA, name="M9"),
            )
        )
        assert added.status is CommandResultStatus.EXECUTED

        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.process_events()

        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert _main_track_id(window) == "v1"
        # Only the real Track Add remains; the stale band drop placed no Clip
        # and created no Track of its own.
        assert [track.name for track in state.project.timeline.tracks] == [
            "V1",
            "A1",
            "M9",
        ]
        assert [track.id for track in state.project.timeline.tracks] == [
            *tracks_before,
            "M9",
        ] or len(_track_ids(window)) == len(tracks_before) + 1
        assert (
            sum(
                len(track.items) for track in state.project.timeline.tracks
            )
            == 3
        )
        assert timeline.media_drag_active() is False
    finally:
        _dispose(window, qt_application)
