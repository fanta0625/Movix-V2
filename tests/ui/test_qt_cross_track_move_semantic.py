"""Semantic UI tests for atomic cross-compatible-track selection move."""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core import Project
from movix.core._project_codec import (
    project_from_bytes,
    project_to_bytes,
)

from tests.ui.support.composite import audio_clip, av_clip, video_clip
from movix.editing import ProjectEditRequest
from movix.editing.project_edits import ReplaceProgramSettingsEdit


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _base_project(name: str, path: Path) -> Project:
    project = Project.create(
        name=name,
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str((path.parent / "clip.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    return project


def _write(path: Path, project: Project) -> Path:
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _video_project_file(path: Path) -> Path:
    project = _base_project("Cross Track Video", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.insert_clip(
        "track-v1",
        video_clip(
            "clip-v1",
            "asset-1",
            "video-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(1),
        ),
    )
    return _write(path, project)


def _audio_project_file(path: Path) -> Path:
    project = _base_project("Cross Track Audio", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="M1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    editor.add_track(name="A2", kind=TrackKind.MEDIA, track_id="track-a2")
    editor.insert_clip(
        "track-a1",
        audio_clip(
            "clip-a1",
            "asset-1",
            "audio-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(1),
        ),
    )
    return _write(path, project)


def _linked_project_file(path: Path) -> Path:
    project = _base_project("Cross Track Linked", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="M1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="M2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.insert_clip(
        "track-v1",
        av_clip(
            "clip-v1",
            "asset-1",
            "video-0",
            "audio-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(1),
        ),
    )
    return _write(path, project)


def _multi_project_file(path: Path, *, lock_v3: bool = False) -> Path:
    project = _base_project("Cross Track Multi", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="M1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="M2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.add_track(name="M3", kind=TrackKind.MEDIA, track_id="track-v3")
    if lock_v3:
        editor.set_track_locked("track-v3", True)
    editor.insert_clip(
        "track-v1",
        av_clip(
            "clip-v1",
            "asset-1",
            "video-0",
            "audio-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(1),
        ),
    )
    editor.insert_clip(
        "track-v2",
        video_clip(
            "clip-v2",
            "asset-1",
            "video-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(5),
        ),
    )
    return _write(path, project)


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _track(session: object, track_id: str) -> object:
    return session.observe().project.timeline.get_track(track_id)


def _track_ids(session: object, track_id: str) -> tuple[str, ...]:
    return tuple(item.id for item in _track(session, track_id).items)


def _open(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    opened = window.open_project(path)
    assert opened is not None
    # The left activity column is full height, so the timeline is narrower
    # than the window; keep the same editing canvas width the drag suites
    # were written against.
    window.resize(1_560, 900)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 2,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    timeline.use_horizontal_scale_1x()
    # This module owns the exact (non-magnetic) secondary-Track Move path, so
    # turn off every non-main MEDIA Track's per-Track magnetic switch for a
    # deterministic baseline; the main Track keeps its magnetic move-out
    # compaction, and the magnetic insert path is covered by the magnetic
    # suites.
    envelope = timeline.root._input_envelope()
    if envelope is not None:
        for track in envelope.snapshot.tracks:
            if track.track_kind != "media" or track.is_main_track:
                continue
            track_id = timeline.root._track_track_id(envelope, track)
            if track_id is not None and timeline.root.magnetic_track_enabled(
                track_id
            ):
                timeline.root.set_magnetic_track_enabled(track_id, False)
    workspace.process_events()
    return workspace, timeline, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_semantic_video_move_cross_track_is_one_transaction(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "video.movix"),
        )
        before = session.observe()
        timeline.select_clip("clip-v1")
        timeline.drag_clip_to_track(
            "clip-v1",
            target_track_index=timeline.track_index("track-v2"),
        )
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == ("clip-v1",),
            description="clip-v1 to land on V2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
        after = session.observe()
        # ``TE-REQ-124``: the emptied source Track is removed in the same Move
        # transaction, so the Project no longer holds an empty track-v1.
        assert all(
            track.id != "track-v1" for track in after.project.timeline.tracks
        )
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.state.is_dirty is True
        assert after.project.timeline.get_clip(
            "clip-v1"
        ).elements[0].source_range == before.project.timeline.get_clip(
            "clip-v1"
        ).elements[0].source_range
        assert timeline.root._selected_clip_ids == ("clip-v1",)
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_visual_keys() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_independent_audio_move_cross_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _audio_project_file(tmp_path / "audio.movix"),
        )
        timeline.drag_clip_to_track(
            "clip-a1",
            target_track_index=timeline.track_index("track-a2"),
        )
        workspace.wait_for(
            lambda: _track_ids(session, "track-a2") == ("clip-a1",),
            description="clip-a1 to land on A2",
            observe=lambda: _track_ids(session, "track-a2"),
        )
        assert _track_ids(session, "track-a2") == ("clip-a1",)
        assert all(
            track.id != "track-a1"
            for track in session.observe().project.timeline.tracks
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_linked_composite_keeps_audio_companion_and_one_card(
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

        timeline.press_clip_body("clip-v1")
        timeline.move_drag_pointer_to_track(timeline.track_index("track-v2"))
        # One composite card, one hit surface, one overlay; the linked Audio
        # companion never becomes a second ghost.
        assert len(timeline.rendered_card_keys()) == 1
        assert len(timeline.drag_overlay_visual_keys()) == 1
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == ("clip-v1",),
            description="linked composite Clip to land on M2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
        assert len(timeline.rendered_card_keys()) == 1
        after = session.observe()
        assert after.editing.history.entry_count == 1
        moved = after.project.timeline.get_clip("clip-v1")
        assert {element.kind.value for element in moved.elements} == {
            "video",
            "audio",
        }
        assert len(after.project.timeline.clips) == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_multi_selection_shares_delta_and_keeps_other_tracks(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _multi_project_file(tmp_path / "multi.movix"),
        )
        timeline.toggle_clip_selection("clip-v2")
        timeline.toggle_clip_selection("clip-v1")
        assert set(timeline.root._selected_clip_ids) == {"clip-v1", "clip-v2"}
        assert timeline.root.selected_clip_id == "clip-v1"

        timeline.drag_clip_to_track(
            "clip-v1",
            target_track_index=timeline.track_index("track-v3"),
            release=False,
        )
        previews = timeline.move_placement_previews()
        assert {row["visualKey"] for row in previews} == {
            timeline.card_key_for_clip("clip-v1"),
            timeline.card_key_for_clip("clip-v2"),
        }
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _track_ids(session, "track-v3") == ("clip-v1",),
            description="selected primary to land on V3",
            observe=lambda: _track_ids(session, "track-v3"),
        )
        after = session.observe()
        # Non-primary members keep their original Track and the same relative
        # offsets; only the pointer primary changes Track.
        assert _track_ids(session, "track-v2") == ("clip-v2",)
        moved = after.project.timeline.get_clip("clip-v1")
        assert {element.kind.value for element in moved.elements} == {
            "video",
            "audio",
        }
        assert all(
            track.id != "track-v1"
            for track in after.project.timeline.tracks
        )
        assert after.project.timeline.get_clip(
            "clip-v1"
        ).timeline_range.start == Time.seconds(1)
        assert after.project.timeline.get_clip(
            "clip-v2"
        ).timeline_range.start == Time.seconds(5)
        assert after.editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_hovered_lane_and_commit_candidate_are_separate(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _multi_project_file(tmp_path / "illegal.movix", lock_v3=True),
        )
        timeline.press_clip_body("clip-v1")
        timeline.move_drag_pointer_to_track(timeline.track_index("track-v3"))
        assert timeline.root._hovered_track_id == "track-v3"
        assert timeline.root._commit_target_track_id is None
        # A locked lane is hovered and rejected, but the pointer's last
        # position never silently falls back to the previous legal lane.
        timeline.move_drag_pointer_to_track(timeline.track_index("track-v2"))
        assert timeline.root._hovered_track_id == "track-v2"
        assert timeline.root._commit_target_track_id == "track-v2"
        assert len(timeline.move_placement_previews()) == 1
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == ("clip-v1", "clip-v2"),
            description="primary to land on V2 alongside clip-v2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
        assert _track_ids(session, "track-v3") == ()
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_negative_time_hard_stops_and_keeps_cross_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "negative.movix"),
        )
        # Leave the pointer on the real editing canvas but request a start
        # before Timeline 0: both the held card and placement frame stop at 0,
        # and the same hovered lane still commits.
        v2_index = timeline.track_index("track-v2")
        key = timeline.card_key_for_clip("clip-v1")
        timeline.press_clip_body("clip-v1")
        timeline.move_drag_pointer_to_lane_time(v2_index, Time.zero())
        assert timeline.root._hovered_track_id == "track-v2"
        assert timeline.root._commit_target_track_id == "track-v2"
        assert timeline.drag_overlay_geometry(key).x == 0
        assert timeline.move_placement_previews()[0]["x"] == 0
        from PySide6.QtCore import QPointF

        zero_point = timeline.lane_window_point(v2_index, Time.zero())
        timeline.move_drag_pointer_to_window_point(
            QPointF(zero_point.x() - 5, zero_point.y())
        )
        assert timeline.drag_overlay_geometry(key).x == 0
        assert timeline.move_placement_previews()[0]["x"] == 0
        assert session.observe().editing.history.entry_count == 0
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == ("clip-v1",),
            description="clip-v1 to land on V2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
        assert session.observe().project.timeline.get_clip(
            "clip-v1"
        ).timeline_range.start == Time.zero()
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_noop_undo_redo_and_escape_cancel(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "noop.movix"),
        )
        timeline.drag_clip_to_track(
            "clip-v1",
            target_track_index=timeline.track_index("track-v1"),
        )
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False

        timeline.drag_clip_to_track(
            "clip-v1",
            target_track_index=timeline.track_index("track-v2"),
            cancel=True,
        )
        assert session.observe().editing.history.entry_count == 0
        assert _track_ids(session, "track-v1") == ("clip-v1",)
        assert timeline.root.has_active_drag is False

        timeline.drag_clip_to_track(
            "clip-v1",
            target_track_index=timeline.track_index("track-v2"),
        )
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == ("clip-v1",),
            description="clip-v1 to land on V2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
        assert session.observe().editing.history.entry_count == 1
        timeline.click_undo()
        workspace.wait_for(
            lambda: _track_ids(session, "track-v1") == ("clip-v1",),
            description="undo to restore V1",
            observe=lambda: _track_ids(session, "track-v1"),
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == ("clip-v1",),
            description="redo to restore V2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_locked_target_rejects_without_falling_back(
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
        timeline.toggle_track_lock(timeline.track_index("track-v2"))
        workspace.wait_for(
            lambda: _track(session, "track-v2").locked is True,
            description="V2 to become locked",
            observe=lambda: _track(session, "track-v2").locked,
        )
        entry_count = session.observe().editing.history.entry_count
        timeline.press_clip_body("clip-v1")
        timeline.move_drag_pointer_to_track(timeline.track_index("track-v2"))
        assert timeline.root._hovered_track_id == "track-v2"
        assert timeline.root._commit_target_track_id is None
        timeline.release_drag_pointer()
        assert session.observe().editing.history.entry_count == entry_count
        assert _track_ids(session, "track-v1") == ("clip-v1",)
        assert _track_ids(session, "track-v2") == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_commit_refreshes_program_monitor_once(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "refresh.movix"),
        )
        state = window.workspace.observe()
        tab = next(tab for tab in state.tabs if tab.is_current)
        runtime = window._tabs_by_id[tab.tab_id]
        preview = runtime.preview_runtime
        assert preview is not None
        refresh_calls: list[object] = []
        refresh_project = preview.refresh_project

        def record_refresh(project, project_path, project_revision=None):
            refresh_calls.append(project_revision)
            return refresh_project(project, project_path, project_revision)

        monkeypatch.setattr(preview, "refresh_project", record_refresh)
        timeline.drag_clip_to_track(
            "clip-v1",
            target_track_index=timeline.track_index("track-v2"),
        )
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == ("clip-v1",),
            description="clip-v1 to land on V2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
        assert len(refresh_calls) == 1
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_stale_revision_and_tab_switch_cancel_without_mutation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "stale.movix"),
        )
        timeline.press_clip_body("clip-v1")
        timeline.move_drag_pointer_to_track(timeline.track_index("track-v2"))
        observation = session.observe()
        competing = session.editing.execute(
            ProjectEditRequest(
                expected=observation.editing.version,
                operations=(
                    ReplaceProgramSettingsEdit(
                        ProgramSettings(
                            FrameRate(30, 1),
                            ProgramCanvas(1280, 720, Fraction(1, 1)),
                        )
                    ),
                ),
                name="Competing edit",
            )
        )
        assert competing.status.value == "committed"
        timeline.release_drag_pointer()
        qt_application.processEvents()
        assert _track_ids(session, "track-v1") == ("clip-v1",)
        assert session.observe().editing.history.entry_count == 1

        # A tab switch during the gesture cancels it with no late mutation.
        window.open_project(_audio_project_file(tmp_path / "second.movix"))
        second_timeline = workspace.timeline()
        second_session = _current_session(window)
        second_timeline.press_clip_body("clip-a1")
        second_timeline.move_drag_pointer_to_track(
            second_timeline.track_index("track-a2")
        )
        first_page = None
        state = window.workspace.observe()
        first_tab = next(tab for tab in state.tabs if not tab.is_current)
        first_page = window._tabs_by_id[first_tab.tab_id].page
        window.tab_widget.setCurrentWidget(first_page)
        qt_application.processEvents()
        assert second_session.observe().editing.history.entry_count == 0
        assert _track_ids(second_session, "track-a1") == ("clip-a1",)
    finally:
        _dispose(window, qt_application)


def _lanes_project_file(
    path: Path,
    *,
    v1_clips: tuple[tuple[str, int], ...],
    v2_clips: tuple[tuple[str, int], ...] = (),
    v3_clip_start: int | None = None,
) -> Path:
    """Build V1..V4 with configurable V1/V2 Clips and an optional V3 collision."""

    project = _base_project("Cross Track Lanes", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.add_track(name="V3", kind=TrackKind.MEDIA, track_id="track-v3")
    editor.add_track(name="V4", kind=TrackKind.MEDIA, track_id="track-v4")
    for track_id, clips in (("track-v1", v1_clips), ("track-v2", v2_clips)):
        for clip_id, start in clips:
            editor.insert_clip(
                track_id,
                video_clip(
                    clip_id,
                    "asset-1",
                    "video-0",
                    duration=Time.seconds(2),
                    timeline_start=Time.seconds(start),
                ),
            )
    if v3_clip_start is not None:
        editor.insert_clip(
            "track-v3",
            video_clip(
                "clip-v3",
                "asset-1",
                "video-0",
                duration=Time.seconds(2),
                timeline_start=Time.seconds(v3_clip_start),
            ),
        )
    return _write(path, project)


def _track_id_set(session: object) -> set[str]:
    return {track.id for track in session.observe().project.timeline.tracks}


def test_semantic_free_drag_follows_every_lane_and_rejects_collision(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "lanes.movix",
                v1_clips=(("clip-a", 1),),
                v3_clip_start=1,
            ),
        )
        assert workspace is not None
        key = timeline.card_key_for_clip("clip-a")
        timeline.press_clip_body("clip-a")

        timeline.move_drag_pointer_to_track(timeline.track_index("track-v2"))
        y_v2 = timeline.drag_overlay_geometry(key).y
        assert timeline.root._hovered_track_id == "track-v2"
        assert timeline.root._commit_target_track_id == "track-v2"

        # V3 collides with the frozen projection, so it is not a commit
        # candidate, but the visual still passes through V3 instead of sticking
        # to the last legal lane.
        timeline.move_drag_pointer_to_track(timeline.track_index("track-v3"))
        y_v3 = timeline.drag_overlay_geometry(key).y
        assert timeline.root._hovered_track_id == "track-v3"
        assert timeline.root._commit_target_track_id is None
        assert timeline.root._rejection_visual is not None
        assert timeline.root._rejection_visual["code"] == "clip_overlap"
        assert timeline.move_placement_previews() == ()

        timeline.move_drag_pointer_to_track(timeline.track_index("track-v4"))
        y_v4 = timeline.drag_overlay_geometry(key).y
        assert timeline.root._hovered_track_id == "track-v4"
        assert timeline.root._commit_target_track_id == "track-v4"
        assert len(timeline.move_placement_previews()) == 1
        assert timeline.root._rejection_visual is None

        # The visual follows the hovered lane. The vertical order is the
        # presentation order (video lanes above the main lane, empty Media
        # lanes in the audio band), so the assertion is monotonic over the
        # rendered lane order rather than over Track names.
        rendered = timeline.visible_track_ids()
        ordered = [track_id for track_id in rendered
                   if track_id in ("track-v2", "track-v3", "track-v4")]
        by_track = {
            "track-v2": y_v2,
            "track-v3": y_v3,
            "track-v4": y_v4,
        }
        ys = [by_track[track_id] for track_id in ordered]
        assert ys == sorted(ys)
        assert len(set(ys)) == 3
        # Hovering never mutates the Project, history or dirty state.
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False

        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _track_ids(session, "track-v4") == ("clip-a",),
            description="clip-a to land on V4",
            observe=lambda: _track_ids(session, "track-v4"),
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_collision_lane_release_has_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "collision.movix",
                v1_clips=(("clip-a", 1),),
                v3_clip_start=1,
            ),
        )
        before = session.observe()
        timeline.press_clip_body("clip-a")
        timeline.move_drag_pointer_to_track(timeline.track_index("track-v3"))
        assert timeline.root._commit_target_track_id is None
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="drag to finish",
        )
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty == before.state.is_dirty
        assert _track_ids(session, "track-v1") == ("clip-a",)
        assert _track_ids(session, "track-v3") == ("clip-v3",)
    finally:
        _dispose(window, qt_application)


def test_semantic_emptied_source_track_is_removed_with_the_move(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "cleanup.movix",
                v1_clips=(("clip-a", 1),),
            ),
        )
        timeline.drag_clip_to_track(
            "clip-a",
            target_track_index=timeline.track_index("track-v2"),
        )
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == ("clip-a",),
            description="clip-a to land on V2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
        assert _track_id_set(session) == {
            "track-v2",
            "track-v3",
            "track-v4",
        }
        assert _track_ids(session, "track-v3") == ()
        assert _track_ids(session, "track-v4") == ()
        assert session.observe().editing.history.entry_count == 1

        timeline.click_undo()
        workspace.wait_for(
            lambda: _track_ids(session, "track-v1") == ("clip-a",),
            description="undo restores V1",
            observe=lambda: _track_ids(session, "track-v1"),
        )
        assert _track_id_set(session) == {
            "track-v1",
            "track-v2",
            "track-v3",
            "track-v4",
        }
        assert session.observe().editing.history.entry_count == 1

        timeline.click_redo()
        workspace.wait_for(
            lambda: "track-v1" not in _track_id_set(session),
            description="redo removes V1 again",
            observe=lambda: _track_id_set(session),
        )
        assert _track_ids(session, "track-v2") == ("clip-a",)

        # Save/Reopen persists the cleaned source Track and the moved Clip.
        window._actions["save"].trigger()
        qt_application.processEvents()
        persisted = project_from_bytes(
            (tmp_path / "cleanup.movix").read_bytes(),
            source_context=ProjectDocumentContext(
                _flavor(),
                str((tmp_path / "cleanup.movix").resolve()).replace("\\", "/"),
            ),
        )
        assert all(
            track.id != "track-v1" for track in persisted.timeline.tracks
        )
        persisted_v2 = tuple(
            item.id for item in persisted.timeline.get_track("track-v2").items
        )
        assert persisted_v2 == ("clip-a",)
    finally:
        _dispose(window, qt_application)


def test_semantic_source_track_with_another_clip_survives_the_move(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "survives.movix",
                v1_clips=(("clip-a", 1), ("clip-b", 5)),
            ),
        )
        timeline.drag_clip_to_track(
            "clip-a",
            target_track_index=timeline.track_index("track-v2"),
        )
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == ("clip-a",),
            description="clip-a to land on V2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
        assert "track-v1" in _track_id_set(session)
        assert _track_ids(session, "track-v1") == ("clip-b",)
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_middle_clip_free_drag_crosses_neighbours_to_later_gap(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "three-same-track.movix",
                v1_clips=(("clip-a", 0), ("clip-b", 2), ("clip-c", 4)),
            ),
        )
        assert workspace is not None
        key = timeline.card_key_for_clip("clip-b")
        pps = timeline.pixels_per_second()
        timeline.press_clip_body("clip-b")

        # Cross the right neighbour C; the overlay keeps following the pointer
        # instead of stopping at the press-time gap boundary (occupied).
        timeline.move_drag_pointer(dx=pps)
        x_a = timeline.drag_overlay_geometry(key).x
        timeline.move_drag_pointer(dx=pps)
        x_b = timeline.drag_overlay_geometry(key).x
        assert x_b - x_a == pytest.approx(pps, abs=1.0)
        assert timeline.root._rejection_visual is not None
        assert timeline.root._rejection_visual["code"] == "clip_overlap"
        assert timeline.root._commit_target_track_id is None

        # Continue well past every neighbour to the exact later gap at 8s.
        timeline.move_drag_pointer(dx=pps * 4)
        x_c = timeline.drag_overlay_geometry(key).x
        assert x_c - x_b == pytest.approx(pps * 4, abs=1.0)
        assert timeline.root._rejection_visual is None
        assert timeline.root._commit_target_track_id == "track-v1"
        assert x_a < x_b < x_c

        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: session.observe()
            .project.timeline.get_clip("clip-b")
            .timeline_range.start
            == Time.seconds(8),
            description="clip-b to land in the later gap at 8s",
        )
        assert session.observe().project.timeline.get_clip(
            "clip-b"
        ).timeline_range.start == Time.seconds(8)
        assert _track_ids(session, "track-v1") == (
            "clip-a",
            "clip-c",
            "clip-b",
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_middle_clip_release_over_neighbour_rejects_without_snap(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "overlap-same-track.movix",
                v1_clips=(("clip-a", 0), ("clip-b", 2), ("clip-c", 4)),
            ),
        )
        before = session.observe()
        key = timeline.card_key_for_clip("clip-b")
        pps = timeline.pixels_per_second()
        timeline.press_clip_body("clip-b")

        # Enter the occupied neighbour range; the exact pointer derived
        # overlay position is preserved, not clamped to a gap boundary.
        timeline.move_drag_pointer(dx=pps * 3)
        overlap_x = timeline.drag_overlay_geometry(key).x
        assert timeline.root._rejection_visual is not None
        assert timeline.root._rejection_visual["code"] == "clip_overlap"
        assert timeline.root._commit_target_track_id is None
        assert timeline.root._hovered_track_id == "track-v1"

        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="drag to finish",
        )
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty == before.state.is_dirty
        assert _track_ids(session, "track-v1") == (
            "clip-a",
            "clip-b",
            "clip-c",
        )
        assert after.project.timeline.get_clip(
            "clip-b"
        ).timeline_range.start == Time.seconds(2)
        assert overlap_x > timeline.rendered_card_geometry(key)["x"]
    finally:
        _dispose(window, qt_application)


def test_cross_track_drag_crosses_occupied_ranges_to_distant_gap(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "occupied-ranges.movix",
                v1_clips=(("clip-src", 0),),
                v2_clips=(("clip-x", 3), ("clip-y", 7)),
            ),
        )
        # Keep the distant destination inside the narrower editing canvas.
        timeline.click_zoom_out()
        key = timeline.card_key_for_clip("clip-src")
        v2_index = timeline.track_index("track-v2")
        assert timeline.lane_window_point(
            v2_index, Time.seconds(10)
        ).x() < timeline.quick_view.width()
        timeline.press_clip_body("clip-src")

        # The pointer first passes the occupied range [4,6) and then reaches
        # the distant free gap [11,13); the overlay X/Y stay continuous.
        timeline.move_drag_pointer_to_lane_time(v2_index, Time.seconds(5))
        occupied_x = timeline.drag_overlay_geometry(key).x
        occupied_y = timeline.drag_overlay_geometry(key).y
        v2 = timeline.rendered_tracks()[v2_index]
        assert v2.geometry.y <= occupied_y <= v2.geometry.y + v2.geometry.height
        assert timeline.root._hovered_track_id == "track-v2"
        assert timeline.root._commit_target_track_id is None
        assert timeline.root._rejection_visual is not None
        assert timeline.root._rejection_visual["code"] == "clip_overlap"

        timeline.move_drag_pointer_to_lane_time(v2_index, Time.seconds(10))
        distant_x = timeline.drag_overlay_geometry(key).x
        distant_y = timeline.drag_overlay_geometry(key).y
        assert distant_x > occupied_x
        assert distant_y == pytest.approx(occupied_y, abs=1.0)
        assert timeline.root._hovered_track_id == "track-v2"
        assert timeline.root._commit_target_track_id == "track-v2"
        assert timeline.root._rejection_visual is None

        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == (
                "clip-x",
                "clip-y",
                "clip-src",
            ),
            description="clip-src to land in the distant V2 gap",
        )
        assert session.observe().project.timeline.get_clip(
            "clip-src"
        ).timeline_range.start == Time.seconds(9)
        # The emptied source Track is removed in the same transaction.
        assert "track-v1" not in _track_id_set(session)
        assert _track_ids(session, "track-v3") == ()
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_cross_track_release_on_occupied_time_rejects_without_fallback(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "occupied-release.movix",
                v1_clips=(("clip-src", 0),),
                v2_clips=(("clip-x", 3),),
            ),
        )
        before = session.observe()
        v2_index = timeline.track_index("track-v2")
        timeline.press_clip_body("clip-src")
        timeline.move_drag_pointer_to_lane_time(v2_index, Time.seconds(4))
        assert timeline.root._hovered_track_id == "track-v2"
        assert timeline.root._commit_target_track_id is None

        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="drag to finish",
        )
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert _track_ids(session, "track-v1") == ("clip-src",)
        assert _track_ids(session, "track-v2") == ("clip-x",)
        assert "track-v3" in _track_id_set(session)
        assert after.project.timeline.get_clip(
            "clip-src"
        ).timeline_range.start == Time.zero()
    finally:
        _dispose(window, qt_application)


def test_cross_track_free_drag_lands_on_empty_track_at_exact_time(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "empty-target.movix",
                v1_clips=(("clip-src", 0),),
            ),
        )
        v3_index = timeline.track_index("track-v3")
        timeline.press_clip_body("clip-src")
        timeline.move_drag_pointer_to_lane_time(v3_index, Time.seconds(8))
        assert timeline.root._hovered_track_id == "track-v3"
        assert timeline.root._commit_target_track_id == "track-v3"
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _track_ids(session, "track-v3") == ("clip-src",),
            description="clip-src to land on the empty V3",
        )
        assert session.observe().project.timeline.get_clip(
            "clip-src"
        ).timeline_range.start == Time.seconds(7)
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_cross_track_free_drag_escape_cancels_without_mutation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "escape.movix",
                v1_clips=(("clip-src", 0),),
                v2_clips=(("clip-x", 3),),
            ),
        )
        v2_index = timeline.track_index("track-v2")
        timeline.press_clip_body("clip-src")
        timeline.move_drag_pointer_to_lane_time(v2_index, Time.seconds(6))
        assert timeline.root._commit_target_track_id == "track-v2"
        timeline.cancel_drag_with_escape()
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().state.is_dirty is False
        assert _track_ids(session, "track-v1") == ("clip-src",)
        assert _track_ids(session, "track-v2") == ("clip-x",)
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_visual_keys() == ()
    finally:
        _dispose(window, qt_application)


def test_free_drag_release_outside_lane_rejects_without_mutation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "outside-lane.movix",
                v1_clips=(("clip-src", 0),),
                v2_clips=(("clip-x", 3),),
            ),
        )
        v2_index = timeline.track_index("track-v2")
        from PySide6.QtCore import QPointF

        quick_view = timeline.quick_view
        outside_points = (
            (
                "ruler",
                lambda: timeline.ruler_window_point(Time.seconds(4)),
            ),
            (
                "gutter",
                lambda: timeline.gutter_window_point(v2_index),
            ),
            (
                "outside-window",
                lambda: QPointF(
                    float(quick_view.width()) + 40.0,
                    float(quick_view.height()) + 40.0,
                ),
            ),
        )
        for name, factory in outside_points:
            key = timeline.card_key_for_clip("clip-src")
            timeline.press_clip_body("clip-src")
            timeline.move_drag_pointer_to_lane_time(
                v2_index,
                Time.seconds(7),
            )
            assert timeline.root._hovered_track_id == "track-v2", name
            assert timeline.root._commit_target_track_id == "track-v2", name

            # Leave the real editing lanes without releasing: the free drag
            # visual keeps following, but there is no target and no candidate.
            timeline.move_drag_pointer_to_window_point(factory())
            assert timeline.root._hovered_track_id is None, name
            assert timeline.root._commit_target_track_id is None, name
            assert timeline.root._rejection_visual is None, name
            assert timeline.drag_overlay_visual_keys() == (key,), name

            timeline.release_drag_pointer()
            workspace.wait_for(
                lambda: timeline.root.has_active_drag is False,
                description=f"{name} release to finish",
            )
            assert session.observe().editing.history.entry_count == 0, name
            assert session.observe().state.is_dirty is False, name
            assert _track_ids(session, "track-v1") == ("clip-src",), name
            assert _track_ids(session, "track-v2") == ("clip-x",), name
            assert _track_ids(session, "track-v3") == (), name
            assert _track_ids(session, "track-v4") == (), name
    finally:
        _dispose(window, qt_application)


def test_free_drag_reentering_legal_lane_commits_at_exact_time(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _lanes_project_file(
                tmp_path / "reenter-lane.movix",
                v1_clips=(("clip-src", 0),),
                v2_clips=(("clip-x", 3),),
            ),
        )
        v2_index = timeline.track_index("track-v2")
        timeline.press_clip_body("clip-src")

        # Leave the lanes, then re-enter a legal lane and commit normally.
        timeline.move_drag_pointer_to_window_point(
            timeline.ruler_window_point(Time.seconds(4))
        )
        assert timeline.root._hovered_track_id is None
        assert timeline.root._commit_target_track_id is None

        timeline.move_drag_pointer_to_lane_time(v2_index, Time.seconds(7))
        assert timeline.root._hovered_track_id == "track-v2"
        assert timeline.root._commit_target_track_id == "track-v2"
        assert timeline.root._rejection_visual is None

        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == (
                "clip-x",
                "clip-src",
            ),
            description="clip-src to commit after re-entering V2",
        )
        assert session.observe().project.timeline.get_clip(
            "clip-src"
        ).timeline_range.start == Time.seconds(6)
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("media_kind", ["video", "audio", "linked"])
def test_free_drag_release_on_blank_canvas_creates_track(
    qt_application: object,
    tmp_path: Path,
    media_kind: str,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            {
                "video": _video_project_file,
                "audio": _audio_project_file,
                "linked": _linked_project_file,
            }[media_kind](tmp_path / "blank-canvas.movix"),
        )
        clip_id = "clip-a1" if media_kind == "audio" else "clip-v1"
        before = session.observe().project
        timeline.press_clip_body(clip_id)

        timeline.move_drag_pointer_to_window_point(
            timeline.new_track_canvas_window_point(Time.seconds(4))
        )
        new_track_id = timeline.root._commit_target_track_id
        assert new_track_id not in {t.id for t in before.timeline.tracks}
        assert new_track_id is not None
        assert timeline.move_new_track_hint_visible()
        preview = timeline.move_placement_previews()
        assert len(preview) == 1
        assert preview[0]["newTrack"] is True
        key = timeline.card_key_for_clip(clip_id)
        ghost = timeline.drag_overlay_geometry(key)
        timeline.move_drag_pointer(dx=0, dy=5)
        assert float(timeline.drag_overlay_geometry(key).y - ghost.y) == (
            pytest.approx(5, abs=1)
        )
        assert timeline.move_placement_previews() == preview
        assert session.observe().editing.history.entry_count == 0

        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="blank-canvas release to finish",
        )
        assert session.observe().editing.history.entry_count == 1
        assert _track_ids(session, new_track_id) == (clip_id,)
        after = session.observe().project
        timeline.click_undo()
        workspace.wait_for(
            lambda: session.observe().project.timeline == before.timeline,
            description="Undo restores source and removes new track",
        )
        assert session.observe().project.sequence == before.sequence
        timeline.click_redo()
        workspace.wait_for(
            lambda: session.observe().project.timeline == after.timeline,
            description="Redo restores exact new track and clip",
        )
        assert session.observe().project.sequence == after.sequence
        window._actions["save"].trigger()
        qt_application.processEvents()
        path = tmp_path / "blank-canvas.movix"
        reopened = project_from_bytes(
            path.read_bytes(),
            source_context=ProjectDocumentContext(
                _flavor(), str(path.resolve()).replace("\\", "/")
            ),
        )
        assert reopened.timeline == after.timeline
        assert reopened.sequence == after.sequence
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize(
    ("pointer_time", "expected_start"),
    [(Time.zero(), Time.zero()), (Time.seconds(5), Time.seconds(4))],
)
def test_first_main_clip_moves_to_new_track_with_second_clip_remaining(
    qt_application: object,
    tmp_path: Path,
    pointer_time: Time,
    expected_start: Time,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project = _base_project("Two main clips", tmp_path / "media")
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="M1", kind=TrackKind.MEDIA, track_id="main")
    editor.add_track(name="M2", kind=TrackKind.MEDIA, track_id="secondary")
    project._replace_main_media_track("main")
    for clip_id, start in (("clip-1", 0), ("clip-2", 2)):
        editor.insert_clip(
            "main",
            video_clip(
                clip_id,
                "asset-1",
                "video-0",
                duration=Time.seconds(2),
                timeline_start=Time.seconds(start),
            ),
        )
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window, qt_application, _write(tmp_path / "two-main.movix", project)
        )
        before = session.observe().project
        timeline.press_clip_body("clip-1")
        timeline.move_drag_pointer_to_window_point(
            timeline.new_track_canvas_window_point(pointer_time)
        )
        new_track_id = timeline.root._commit_target_track_id
        assert new_track_id is not None
        assert timeline.move_new_track_hint_visible()
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="first main Clip moves to a fresh secondary Track",
        )
        after = session.observe().project
        assert after.sequence.main_media_track_id == "main"
        assert _track_ids(session, "main") == ("clip-2",)
        assert after.timeline.get_clip("clip-2").timeline_range.start == Time.zero()
        assert _track_ids(session, new_track_id) == ("clip-1",)
        assert after.timeline.get_clip("clip-1").timeline_range.start == (
            expected_start
        )
        timeline.click_undo()
        workspace.wait_for(
            lambda: session.observe().project.timeline == before.timeline,
            description="Undo restores both main Track Clips",
        )
    finally:
        _dispose(window, qt_application)


def test_first_linked_main_clip_moves_to_new_tracks_without_audio_collision(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project = _base_project("Two linked main clips", tmp_path / "media")
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="M1", kind=TrackKind.MEDIA, track_id="main")
    editor.add_track(name="M2", kind=TrackKind.MEDIA, track_id="secondary")
    project._replace_main_media_track("main")
    for suffix, start in (("1", 0), ("2", 2)):
        editor.insert_clip(
            "main",
            av_clip(
                f"clip-{suffix}",
                "asset-1",
                "video-0",
                "audio-0",
                duration=Time.seconds(2),
                timeline_start=Time.seconds(start),
            ),
        )
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _write(tmp_path / "two-linked-main.movix", project),
        )
        before = session.observe().project
        timeline.press_clip_body("clip-1")
        timeline.move_drag_pointer_to_window_point(
            timeline.new_track_canvas_window_point(Time.zero())
        )
        new_video_track_id = timeline.root._commit_target_track_id
        assert new_video_track_id is not None
        assert timeline.move_new_track_hint_visible()
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="linked main Clip moves to a fresh Media Track",
        )
        after = session.observe().project
        assert _track_ids(session, new_video_track_id) == ("clip-1",)
        assert _track_ids(session, "main") == ("clip-2",)
        moved = after.timeline.get_clip("clip-1")
        assert {element.kind.value for element in moved.elements} == {
            "video",
            "audio",
        }
        assert after.timeline.get_clip("clip-2").timeline_range.start == Time.zero()
        timeline.click_undo()
        workspace.wait_for(
            lambda: session.observe().project.timeline == before.timeline,
            description="Undo restores both linked main Clips",
        )
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("clip_id", ["head", "middle", "tail"])
def test_three_clip_secondary_move_to_new_track_preserves_other_clips(
    qt_application: object,
    tmp_path: Path,
    clip_id: str,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        project = _base_project("Three secondary clips", tmp_path / "media")
        editor = project.edit_timeline(project.timeline.id)
        editor.add_track(name="M1", kind=TrackKind.MEDIA, track_id="main")
        editor.add_track(name="M2", kind=TrackKind.MEDIA, track_id="secondary")
        project._replace_main_media_track("main")
        for item_id, start in (("head", 0), ("middle", 3), ("tail", 6)):
            editor.insert_clip(
                "secondary",
                video_clip(
                    item_id,
                    "asset-1",
                    "video-0",
                    duration=Time.seconds(2),
                    timeline_start=Time.seconds(start),
                ),
            )
        workspace, timeline, session = _open(
            window, qt_application, _write(tmp_path / "three.movix", project)
        )
        before = session.observe().project
        timeline.press_clip_body(clip_id)
        timeline.move_drag_pointer_to_window_point(
            timeline.new_track_canvas_window_point(Time.seconds(5))
        )
        new_track_id = timeline.root._commit_target_track_id
        assert timeline.move_new_track_hint_visible()
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="one Clip moves to a fresh secondary Track",
        )
        after = session.observe().project
        assert after.sequence.main_media_track_id == "main"
        assert _track_ids(session, new_track_id) == (clip_id,)
        assert after.timeline.get_track("secondary").items == tuple(
            item for item in before.timeline.get_track("secondary").items
            if item.id != clip_id
        )
        timeline.click_undo()
        workspace.wait_for(
            lambda: session.observe().project.timeline == before.timeline,
            description="Undo restores all three secondary Clips",
        )
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("exit_target", ["escape", "ruler", "existing"])
def test_new_track_preview_does_not_commit_after_leaving_the_region(
    qt_application: object,
    tmp_path: Path,
    exit_target: str,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "cancel-new-track.movix"),
        )
        before = session.observe().project
        timeline.press_clip_body("clip-v1")
        timeline.move_drag_pointer_to_window_point(
            timeline.new_track_canvas_window_point(Time.seconds(4))
        )
        reserved_id = timeline.root._commit_target_track_id
        assert reserved_id is not None
        assert timeline.move_new_track_hint_visible()
        if exit_target == "escape":
            timeline.cancel_drag_with_escape()
        else:
            if exit_target == "ruler":
                timeline.move_drag_pointer_to_window_point(
                    timeline.ruler_window_point(Time.seconds(4))
                )
            else:
                timeline.move_drag_pointer_to_track(
                    timeline.track_index("track-v2")
                )
            assert not timeline.move_new_track_hint_visible()
            timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: not timeline.root.has_active_drag,
            description="new-track preview exits without creating its Track",
        )
        after = session.observe()
        assert reserved_id not in {t.id for t in after.project.timeline.tracks}
        if exit_target == "existing":
            assert _track_ids(session, "track-v2") == ("clip-v1",)
            assert after.editing.history.entry_count == 1
        else:
            assert after.project.timeline == before.timeline
            assert after.editing.history.entry_count == 0
            assert not after.state.is_dirty
    finally:
        _dispose(window, qt_application)


def test_clip_move_new_track_band_remains_reachable_in_a_full_viewport(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project = _base_project("Full track stack", tmp_path / "media")
    editor = project.edit_timeline(project.timeline.id)
    for index in range(12):
        editor.add_track(
            name=f"M{index + 1}",
            kind=TrackKind.MEDIA,
            track_id=f"v{index}",
        )
    editor.insert_clip(
        "v0",
        video_clip(
            "clip",
            "asset-1",
            "video-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(1),
        ),
    )
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window, qt_application, _write(tmp_path / "stack.movix", project)
        )
        before_max = timeline.root._scrollbar_layout.vertical_max_offset
        timeline.press_clip_body("clip")
        assert timeline.root._scrollbar_layout.vertical_max_offset > before_max
        timeline.wheel_over_timeline(-12000)
        timeline.move_drag_pointer_to_window_point(
            timeline.new_track_canvas_window_point(Time.seconds(4))
        )
        new_id = timeline.root._commit_target_track_id
        assert timeline.move_new_track_hint_visible()
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="scrolled Move creates the last Track",
        )
        assert _track_ids(session, new_id) == ("clip",)
        assert timeline.vertical_scroll_offset() > 0
    finally:
        _dispose(window, qt_application)
