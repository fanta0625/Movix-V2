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
    window.hide()
    window.deleteLater()
    if application is not None:
        application.processEvents()


def _make_project_file(
    tmp_path: Path,
    *,
    main_track: bool = True,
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
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    for clip_id, start, duration in (
        ("clip-a", 0, 3),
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
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="sync-asset",
        stream_id="video-stream-0",
        at=_seconds(7),
        source_range=TimeRange(_seconds(0), _seconds(2)),
        clip_id="overlay-downstream",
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


def _inserted_duration(window: Any, clip_id: str) -> Time:
    project = _session(window).observe().project
    item = project.timeline.get_item(clip_id)
    return item.timeline_range.duration


def _open(window: Any, application: Any, project_file: Path) -> WorkspaceDriver:
    opened = window.open_project(project_file)
    assert opened is not None
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.track_count() == 3,
        description="three tracks rendered",
        observe=timeline.track_count,
    )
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

        timeline.press_clip_body("clip-c")
        timeline.move_drag_pointer(dx=-7 * pixels_per_second)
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
