"""Semantic Qt tests for the main video Track identity and magnetic edits.

Covers the ``TE-REQ-095``-``TE-REQ-112`` product path through real Qt controls:
track-header main badge and menu, the session-only magnetic toggle, magnetic
Media Panel drop, main-Track Move/reorder, Delete and end Trim, plus
Undo/Redo and Save/Reopen.
"""

from __future__ import annotations

from fractions import Fraction
import os
from pathlib import Path
import shutil
import time
from typing import Any

import pytest

from movix.core import (
    FrameRate,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
    Time,
    TimeRange,
    TrackKind,
    target_project_from_v04_bytes,
    target_project_to_v04_bytes,
)

from tests.ui.support.semantic import WorkspaceDriver


pytest.importorskip("PySide6")


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_RATE = FrameRate(30, 1)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _seconds(value: int) -> Time:
    return Time.frames(value * 30, _RATE)


def _dispose(window: object, application: object) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    window.hide()
    window.deleteLater()
    if application is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        application.processEvents()


def _make_project_file(
    tmp_path: Path,
    *,
    main_track: bool = True,
    linked: bool = False,
    extra_video_track: bool = False,
    straddling_audio: bool = False,
    overlay: bool = True,
    filename: str = "magnetic.movix.json",
) -> Path:
    fixture = _FIXTURES / "av_sync_preview_project.movix.json"
    shutil.copy2(
        (_FIXTURES / "av_sync_preview.mp4").resolve(),
        tmp_path / "av_sync_preview.mp4",
    )
    source_context = ProjectDocumentContext(
        _flavor(), str(fixture.resolve()).replace("\\", "/")
    )
    project = target_project_from_v04_bytes(
        fixture.read_bytes(), source_context=source_context
    )
    editor = project.edit_timeline(project.timeline.id)
    for link in tuple(project.timeline.av_clip_links):
        editor.delete_linked_av(link.id)
    for track in tuple(project.timeline.tracks):
        for item in tuple(track.items):
            editor.delete_clip(item.id)
    for track in tuple(project.timeline.tracks):
        editor.remove_track(track.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2")
    if extra_video_track:
        editor.add_track(name="V3", kind=TrackKind.VIDEO, track_id="track-v3")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    if linked:
        editor.insert_linked_av_clips(
            video_track_id="track-v1",
            audio_track_id="track-a1",
            asset_id="sync-asset",
            video_stream_id="video-stream-0",
            audio_stream_id="audio-stream-1",
            at=_seconds(0),
            asset_source_range=TimeRange(_seconds(0), _seconds(2)),
            video_clip_id="linked-video",
            audio_clip_id="linked-audio",
            link_id="link-magnetic",
        )
    else:
        editor.insert_media_clip(
            track_id="track-v1",
            asset_id="sync-asset",
            stream_id="video-stream-0",
            at=_seconds(0),
            source_range=TimeRange(_seconds(0), _seconds(3)),
            clip_id="clip-a",
        )
    for clip_id, start, duration in (
        ("clip-b", 3, 4),
        ("clip-c", 7, 2),
    ):
        editor.insert_media_clip(
            track_id="track-v1",
            asset_id="sync-asset",
            stream_id="video-stream-0",
            at=_seconds(start),
            source_range=TimeRange(_seconds(0), _seconds(duration)),
            clip_id=clip_id,
        )
    if overlay:
        editor.insert_media_clip(
            track_id="track-v2",
            asset_id="sync-asset",
            stream_id="video-stream-0",
            at=_seconds(7),
            source_range=TimeRange(_seconds(0), _seconds(2)),
            clip_id="overlay-downstream",
        )
    if straddling_audio:
        # A companion-track item crossing the magnetic boundary cannot be
        # displaced by the insert, so the drop must report its collision.
        editor.insert_media_clip(
            track_id="track-a1",
            asset_id="sync-asset",
            stream_id="audio-stream-1",
            at=_seconds(6),
            source_range=TimeRange(_seconds(0), _seconds(3)),
            clip_id="straddling-audio",
        )
    if main_track:
        editor.set_main_video_track("track-v1")
    path = tmp_path / filename
    target_context = ProjectDocumentContext(
        _flavor(), str(path.resolve()).replace("\\", "/")
    )
    path.write_bytes(
        target_project_to_v04_bytes(project, target_context=target_context)
    )
    return path


def _session(window: Any) -> Any:
    target = window._command_router.snapshot().current_target
    assert target is not None
    return window._workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _starts(window: Any, track_id: str) -> dict[str, Time]:
    project = _session(window).observe().project
    return {
        item.id: item.timeline_range.start
        for item in project.timeline.get_track(track_id).items
    }


def _wait_for_render_ready(
    workspace: WorkspaceDriver,
    timeline: Any,
    *,
    stable_ms: float = 150.0,
    timeout_ms: int = 5_000,
) -> None:
    """Wait until the accepted Timeline render generation stops advancing.

    A gesture started while a render is in flight is cancelled when that render
    lands (``publish_drag_overlay`` rejects a stale generation). The tests wait
    for an explicit quiescent generation instead of sleeping or silently
    retrying the gesture, so a real product regression cannot be masked.
    """

    adapter = timeline.root
    state: dict[str, Any] = {"generation": None, "since": None}

    def settled() -> bool:
        envelope = adapter._input_envelope()
        current = None if envelope is None else envelope.render_generation
        now = time.monotonic()
        if current is None:
            state["generation"] = None
            state["since"] = None
            return False
        if current != state["generation"]:
            state["generation"] = current
            state["since"] = now
            return False
        return (
            state["since"] is not None
            and (now - state["since"]) * 1_000.0 >= stable_ms
        )

    workspace.wait_for(
        settled,
        description="a quiescent Timeline render generation",
        observe=lambda: state["generation"],
        timeout_ms=timeout_ms,
    )


def _begin_body_move(
    workspace: WorkspaceDriver,
    timeline: Any,
    clip_id: str,
    *,
    target_index: int | None = None,
    dx: float = 0.0,
) -> None:
    """Start exactly one body-move gesture and assert its ghost armed."""

    _wait_for_render_ready(workspace, timeline)
    timeline.press_clip_body(clip_id)
    if target_index is None:
        timeline.move_drag_pointer(dx=dx)
    else:
        timeline.move_drag_pointer_to_track(target_index, dx=dx)
    assert timeline.root.has_active_drag is True
    assert timeline.drag_overlay_geometries(), "move ghost did not arm"


def _inserted_duration(window: Any, clip_id: str) -> Time:
    project = _session(window).observe().project
    item = project.timeline.get_item(clip_id)
    return item.timeline_range.duration


def _open(
    window: Any,
    application: Any,
    project_file: Path,
    *,
    expected_tracks: int = 3,
) -> WorkspaceDriver:
    opened = window.open_project(project_file)
    assert opened is not None
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.track_count() == expected_tracks,
        description=f"{expected_tracks} tracks rendered",
        observe=timeline.track_count,
    )
    # Wait for an explicit quiescent render before any gesture, so the first
    # press is never cancelled by a late render generation.
    _wait_for_render_ready(workspace, timeline)
    if timeline.root._input_envelope().viewport.horizontal_scale != Fraction(1, 1):
        timeline.root._propose_horizontal_scale(Fraction(1, 1))
        workspace.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale == Fraction(1, 1),
            description="1x horizontal scale",
            timeout_ms=5_000,
        )
        _wait_for_render_ready(workspace, timeline)
    return workspace


def test_semantic_main_track_badge_menu_undo_redo_save_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, main_track=False)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)

        assert _session(window).observe().project.sequence.main_video_track_id is None
        assert timeline.main_badge_visible(0) is False
        assert timeline.magnetic_button_visible(0) is False

        timeline.set_main_track(0)
        workspace.wait_for(
            lambda: timeline.main_badge_visible(0) is True,
            description="main badge appears",
            observe=lambda: timeline.main_badge_visible(0),
        )
        assert _session(window).observe().project.sequence.main_video_track_id == (
            "track-v1"
        )
        assert timeline.main_badge_text(0) in {"MAIN", "主轨"}
        assert timeline.magnetic_button_visible(0) is True
        assert timeline.magnetic_button_visible(1) is False
        assert timeline.magnetic_enabled() is True

        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.main_badge_visible(0) is False,
            description="undo clears main badge",
            observe=lambda: timeline.main_badge_visible(0),
        )
        assert _session(window).observe().project.sequence.main_video_track_id is None

        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.main_badge_visible(0) is True,
            description="redo restores main badge",
            observe=lambda: timeline.main_badge_visible(0),
        )

        window._actions["save"].trigger()
        qt_application.processEvents()
        context = ProjectDocumentContext(
            _flavor(), str(project_file.resolve()).replace("\\", "/")
        )
        persisted = target_project_from_v04_bytes(
            project_file.read_bytes(),
            source_context=context,
        )
        assert persisted.sequence.main_video_track_id == "track-v1"

        timeline.clear_main_track(0)
        workspace.wait_for(
            lambda: timeline.main_badge_visible(0) is False,
            description="clear main track removes badge",
            observe=lambda: timeline.main_badge_visible(0),
        )
        assert _session(window).observe().project.sequence.main_video_track_id is None
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_toggle_is_session_only(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        before_revision = session.observe().state.project_revision

        assert timeline.magnetic_enabled() is True
        assert timeline.magnetic_button_active(0) is True
        timeline.toggle_magnetic(0)
        workspace.wait_for(
            lambda: timeline.magnetic_enabled() is False,
            description="magnetic toggle turns off",
            observe=timeline.magnetic_enabled,
        )
        assert timeline.magnetic_button_active(0) is False
        assert session.observe().state.project_revision == before_revision

        timeline.toggle_magnetic(0)
        workspace.wait_for(
            lambda: timeline.magnetic_enabled() is True,
            description="magnetic toggle turns back on",
            observe=timeline.magnetic_enabled,
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_delete_compacts_main_and_sync_locked(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()

        timeline.select_clip("clip-b")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("clip-c") == _seconds(3),
            description="magnetic delete compacts main track",
            observe=lambda: _starts(window, "track-v1"),
        )
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(3)

        timeline.click_undo()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("clip-c") == _seconds(7),
            description="undo restores deleted clip",
            observe=lambda: _starts(window, "track-v1"),
        )
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_delete_last_clip_clears_all_tracks_and_main_identity(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-017``/``TE-SC-040``: deleting the last Clip clears the Tracks.

    While any Clip remains, the Tracks with content and unrelated empty Tracks
    stay; the delete that leaves no Clip at all removes every Track and the
    main video Track identity in one history entry. Undo restores them and
    Redo clears again.
    """

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, overlay=False)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        assert timeline.track_count() == 3

        for clip_id in ("clip-a", "clip-b"):
            timeline.select_clip(clip_id)
            timeline.press_delete_key()
            workspace.wait_for(
                lambda c=clip_id: c not in _starts(window, "track-v1"),
                description=f"magnetic delete removes {clip_id}",
                observe=lambda: _starts(window, "track-v1"),
            )
        # A Clip remains, so every Track is kept.
        assert len(_starts(window, "track-v1")) == 1
        assert timeline.track_count() == 3
        assert (
            session.observe().project.sequence.main_video_track_id == "track-v1"
        )

        timeline.select_clip("clip-c")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: timeline.track_count() == 0,
            description="deleting the last Clip clears every Track",
            observe=timeline.track_count,
        )
        state = session.observe()
        assert state.project.timeline.tracks == ()
        assert state.project.sequence.main_video_track_id is None
        assert len(timeline.rendered_card_keys()) == 0
        # One history entry for the single delete that cleared the Tracks.
        assert state.editing.history.next_undo is not None

        timeline.click_undo()
        workspace.wait_for(
            lambda: timeline.track_count() == 3,
            description="undo restores the cleared Tracks",
            observe=timeline.track_count,
        )
        restored = session.observe().project
        assert [track.id for track in restored.timeline.tracks] == [
            "track-v1",
            "track-v2",
            "track-a1",
        ]
        assert restored.sequence.main_video_track_id == "track-v1"
        assert list(_starts(window, "track-v1")) == ["clip-c"]

        timeline.click_redo()
        workspace.wait_for(
            lambda: timeline.track_count() == 0,
            description="redo clears the Tracks again",
            observe=timeline.track_count,
        )
        assert session.observe().project.timeline.tracks == ()
        assert session.observe().project.sequence.main_video_track_id is None
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_end_trim_ripples_downstream(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        pixels_per_second = timeline.pixels_per_second()

        _wait_for_render_ready(workspace, timeline)
        timeline.trim_clip_end("clip-a", -pixels_per_second)
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("clip-b") == _seconds(2),
            description="magnetic end trim ripples downstream",
            observe=lambda: _starts(window, "track-v1"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-v1").get("clip-c") == _seconds(6)
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(6)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_reorder_moves_c_before_a(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        pixels_per_second = timeline.pixels_per_second()

        _begin_body_move(
            workspace,
            timeline,
            "clip-c",
            dx=-7 * pixels_per_second,
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("clip-c") == _seconds(0),
            description="magnetic reorder moves C to the front",
            observe=lambda: _starts(window, "track-v1"),
            timeout_ms=15_000,
        )
        starts = _starts(window, "track-v1")
        assert starts["clip-a"] == _seconds(2)
        assert starts["clip-b"] == _seconds(5)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_media_drop_inserts_at_boundary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()

        media = workspace.media_panel()
        asset_id = media.root.projections[0].asset_id
        point = timeline.lane_global_point(0, _seconds(4))
        media.drag_asset_over(asset_id, (point,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        workspace.release_media_drag_at(point)
        workspace.wait_for(
            lambda: len(
                _session(window)
                .observe()
                .project.timeline.get_track("track-v1")
                .items
            )
            == 4,
            description="magnetic drop inserts one clip",
            timeout_ms=15_000,
            observe=lambda: len(
                _session(window)
                .observe()
                .project.timeline.get_track("track-v1")
                .items
            ),
        )
        starts = _starts(window, "track-v1")
        inserted = next(
            clip_id
            for clip_id in starts
            if clip_id not in {"clip-a", "clip-b", "clip-c"}
        )
        duration = _inserted_duration(window, inserted)
        assert starts["clip-a"] == _seconds(0)
        assert starts[inserted] == _seconds(3)
        assert starts["clip-b"] == _seconds(3) + duration
        assert starts["clip-c"] == _seconds(7) + duration
        assert (
            _starts(window, "track-v2").get("overlay-downstream")
            == _seconds(7) + duration
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_media_drop_straddling_overlay_blocks(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A companion item straddling the insert boundary is not displaced.

    ``TE-REQ-102``: a magnetic insert only pushes participating items that
    start at or after the snapped boundary ``p``. A linked companion item
    crossing ``p`` cannot be displaced, so the ghost must report the real
    collision instead of promising an insert the commit would reject.
    """

    from movix.ui.qt import WorkspaceWindow

    # A1 holds [6, 9); a 7s main-track drop snaps to boundary 7, so the linked
    # audio companion cannot land at [7, 7+D) without colliding.
    project_file = _make_project_file(tmp_path, straddling_audio=True)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        media = workspace.media_panel()
        asset_id = media.root.projections[0].asset_id

        point = timeline.lane_global_point(0, _seconds(7))
        media.drag_asset_over(asset_id, (point,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is False
        assert ghost.get("blockerCode") == "target_collision"

        workspace.release_media_drag_at(point)
        workspace.process_events()
        assert set(_starts(window, "track-v1")) == {
            "clip-a",
            "clip-b",
            "clip-c",
        }
        assert _starts(window, "track-a1") == {
            "straddling-audio": _seconds(6)
        }
        assert _session(window).observe().editing.history.entry_count == 0

        # The same companion item starts at 6, so an insert at the earlier
        # boundary 3 will displace it and the ghost may promise the drop.
        earlier = timeline.lane_global_point(0, _seconds(4))
        media.drag_asset_over(asset_id, (earlier,))
        assert timeline.placement_ghost().get("valid") is True
        media.cancel_asset_drag()
        workspace.process_events()
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_move_out_compacts_target_and_places_exactly(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        pixels_per_second = timeline.pixels_per_second()

        # Drag past the compacted gap; the sync-locked target lane compacts
        # overlay-downstream to [4,6), so the 3s primary can only land in [0,1].
        # The ghost must hard-stop at the same final-state bound the commit uses.
        _begin_body_move(
            workspace,
            timeline,
            "clip-a",
            target_index=timeline.track_index("track-v2"),
            dx=3 * pixels_per_second,
        )
        clip_key = timeline.card_key_for_clip("clip-a")
        ghost = next(
            item
            for item in timeline.drag_overlay_geometries()
            if item[0] == clip_key
        )
        assert abs(ghost[1] - 1 * pixels_per_second) <= 1
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("clip-a") == _seconds(1),
            description="clip-a lands on the compacted V2 bound",
            observe=lambda: _starts(window, "track-v2"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(4)
        assert _starts(window, "track-v1").get("clip-b") == _seconds(0)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(4)
        assert session.observe().editing.history.entry_count == 1

        window._actions["save"].trigger()
        qt_application.processEvents()
        context = ProjectDocumentContext(
            _flavor(), str(project_file.resolve()).replace("\\", "/")
        )
        persisted = target_project_from_v04_bytes(
            project_file.read_bytes(),
            source_context=context,
        )
        persisted_v2 = {
            item.id: item.timeline_range.start
            for item in persisted.timeline.get_track("track-v2").items
        }
        assert persisted_v2["clip-a"] == _seconds(1)
        assert persisted_v2["overlay-downstream"] == _seconds(4)

        timeline.click_undo()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("clip-a") == _seconds(0),
            description="undo restores clip-a on V1",
            observe=lambda: _starts(window, "track-v1"),
        )
        assert _starts(window, "track-v2").get("clip-a") is None
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_move_in_inserts_at_boundary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        pixels_per_second = timeline.pixels_per_second()

        main_index = timeline.track_index("track-v1")
        _begin_body_move(
            workspace,
            timeline,
            "overlay-downstream",
            target_index=main_index,
            dx=-4 * pixels_per_second,
        )
        overlay_key = timeline.card_key_for_clip("overlay-downstream")
        ghost = next(
            item
            for item in timeline.drag_overlay_geometries()
            if item[0] == overlay_key
        )
        assert abs(ghost[1] - 3 * pixels_per_second) <= 1
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v1").get("overlay-downstream")
            == _seconds(3),
            description="overlay inserts at the main boundary",
            observe=lambda: _starts(window, "track-v1"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-v1").get("clip-b") == _seconds(5)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(9)
        assert _starts(window, "track-v2").get("overlay-downstream") is None
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_move_out_linked_pair_keeps_companion(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, linked=True)
    window = WorkspaceWindow()
    try:
        # A linked-only Audio Track is not separately rendered (TE-REQ-026B).
        workspace = _open(
            window,
            qt_application,
            project_file,
            expected_tracks=2,
        )
        timeline = workspace.timeline()
        session = _session(window)

        _begin_body_move(
            workspace,
            timeline,
            "linked-video",
            target_index=timeline.track_index("track-v2"),
        )
        assert len(timeline.drag_overlay_visual_keys()) == 1
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("linked-video")
            == _seconds(0),
            description="linked video primary lands on V2",
            observe=lambda: _starts(window, "track-v2"),
            timeout_ms=15_000,
        )
        assert _starts(window, "track-a1").get("linked-audio") == _seconds(0)
        assert _starts(window, "track-v1").get("clip-b") == _seconds(1)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(5)
        project = session.observe().project
        video = project.timeline.get_item("linked-video")
        audio = project.timeline.get_item("linked-audio")
        assert video.timeline_range == audio.timeline_range
        assert project.timeline.find_av_clip_link_for_clip("linked-video") is not None
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_cross_track_mixed_selection_rejected(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)

        timeline.toggle_clip_selection("overlay-downstream")
        timeline.toggle_clip_selection("clip-b")
        assert set(timeline.root._selected_clip_ids) == {
            "clip-b",
            "overlay-downstream",
        }
        entry_count = session.observe().editing.history.entry_count
        _begin_body_move(
            workspace,
            timeline,
            "clip-b",
            target_index=timeline.track_index("track-v2"),
        )
        timeline.release_drag_pointer()
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == entry_count
        assert _starts(window, "track-v1").get("clip-b") == _seconds(3)
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_off_cross_track_stays_exact(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()

        timeline.toggle_magnetic(0)
        workspace.wait_for(
            lambda: timeline.magnetic_enabled() is False,
            description="magnetic toggle turns off",
            observe=timeline.magnetic_enabled,
        )
        _begin_body_move(
            workspace,
            timeline,
            "clip-b",
            target_index=timeline.track_index("track-v2"),
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _starts(window, "track-v2").get("clip-b") == _seconds(3),
            description="clip-b lands exactly on V2 with magnetic off",
            observe=lambda: _starts(window, "track-v2"),
            timeout_ms=15_000,
        )
        # Magnetic off keeps the main Track gap untouched.
        assert _starts(window, "track-v1").get("clip-c") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_cross_track_escape_cancel_has_no_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)
        entry_count = session.observe().editing.history.entry_count

        _begin_body_move(
            workspace,
            timeline,
            "clip-b",
            target_index=timeline.track_index("track-v2"),
        )
        timeline.cancel_drag_with_escape()
        assert timeline.root.has_active_drag is False
        assert session.observe().editing.history.entry_count == entry_count
        assert _starts(window, "track-v1").get("clip-b") == _seconds(3)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_cross_track_locked_participant_rejected(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path, extra_video_track=True)
    window = WorkspaceWindow()
    try:
        workspace = _open(
            window,
            qt_application,
            project_file,
            expected_tracks=4,
        )
        timeline = workspace.timeline()
        session = _session(window)

        # V2 is sync_locked and holds overlay-downstream; the source compaction
        # must shift it, so locking it makes the whole move reject.
        timeline.toggle_track_lock(timeline.track_index("track-v2"))
        workspace.wait_for(
            lambda: _session(window)
            .observe()
            .project.timeline.get_track("track-v2")
            .locked
            is True,
            description="V2 to become locked",
            observe=lambda: _session(window)
            .observe()
            .project.timeline.get_track("track-v2")
            .locked,
        )
        entry_count = session.observe().editing.history.entry_count
        _begin_body_move(
            workspace,
            timeline,
            "clip-b",
            target_index=timeline.track_index("track-v3"),
        )
        timeline.release_drag_pointer()
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == entry_count
        assert _starts(window, "track-v1").get("clip-b") == _seconds(3)
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
        assert _starts(window, "track-v3").get("clip-b") is None
    finally:
        _dispose(window, qt_application)


def test_semantic_magnetic_cross_track_stale_release_is_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.editing import (
        ProjectEditRequest,
        ReplaceProgramSettingsEdit,
    )
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        session = _session(window)

        _begin_body_move(
            workspace,
            timeline,
            "clip-a",
            target_index=timeline.track_index("track-v2"),
        )
        observation = session.observe()
        session.editing.execute(
            ProjectEditRequest(
                expected=observation.editing.version,
                operations=(
                    ReplaceProgramSettingsEdit(
                        ProgramSettings(
                            FrameRate(25, 1),
                            ProgramCanvas(1280, 720, Fraction(1, 1)),
                        )
                    ),
                ),
                name="Competing edit",
            )
        )
        # The stale release must not add a second entry or mutate the Timeline.
        timeline.release_drag_pointer()
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == 1
        assert _starts(window, "track-v1").get("clip-a") == _seconds(0)
        assert _starts(window, "track-v2").get("clip-a") is None
        assert _starts(window, "track-v2").get("overlay-downstream") == _seconds(7)
    finally:
        _dispose(window, qt_application)
