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
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    target_project_to_v04_bytes,
)
from movix.editing import ProjectEditRequest, ReplaceProgramSettingsEdit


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
    path.write_bytes(target_project_to_v04_bytes(project, target_context=context))
    return path


def _video_project_file(path: Path) -> Path:
    project = _base_project("Cross Track Video", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2")
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-v1",
    )
    return _write(path, project)


def _audio_project_file(path: Path) -> Path:
    project = _base_project("Cross Track Audio", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.add_track(name="A2", kind=TrackKind.AUDIO, track_id="track-a2")
    editor.insert_media_clip(
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-a1",
    )
    return _write(path, project)


def _linked_project_file(path: Path) -> Path:
    project = _base_project("Cross Track Linked", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.add_track(name="A2", kind=TrackKind.AUDIO, track_id="track-a2")
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(1),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
    )
    return _write(path, project)


def _multi_project_file(path: Path) -> Path:
    project = _base_project("Cross Track Multi", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2")
    editor.add_track(name="V3", kind=TrackKind.VIDEO, track_id="track-v3")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.add_track(name="A2", kind=TrackKind.AUDIO, track_id="track-a2")
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(1),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
    )
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(5),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-v2",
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
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 2,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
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
        assert _track_ids(session, "track-v1") == ()
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.state.is_dirty is True
        assert after.project.timeline.get_item(
            "clip-v1"
        ).source_range == before.project.timeline.get_item("clip-v1").source_range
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
        assert _track_ids(session, "track-a1") == ()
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
            description="linked video primary to land on V2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
        assert _track_ids(session, "track-a1") == ("clip-a1",)
        assert len(timeline.rendered_card_keys()) == 1
        after = session.observe()
        assert after.editing.history.entry_count == 1
        video = after.project.timeline.get_item("clip-v1")
        audio = after.project.timeline.get_item("clip-a1")
        assert video.timeline_range == audio.timeline_range
        assert after.project.timeline.find_av_clip_link_for_clip("clip-v1") is not None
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
        )
        workspace.wait_for(
            lambda: _track_ids(session, "track-v3") == ("clip-v1",),
            description="selected primary to land on V3",
            observe=lambda: _track_ids(session, "track-v3"),
        )
        after = session.observe()
        # Non-primary members keep their original Track and the same relative
        # offsets; only the pointer primary changes Track.
        assert _track_ids(session, "track-v1") == ()
        assert _track_ids(session, "track-v2") == ("clip-v2",)
        assert _track_ids(session, "track-a1") == ("clip-a1",)
        assert after.project.timeline.get_item(
            "clip-v1"
        ).timeline_range.start == Time.seconds(1)
        assert after.project.timeline.get_item(
            "clip-v2"
        ).timeline_range.start == Time.seconds(5)
        assert after.editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_illegal_target_keeps_last_legal_projection(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _multi_project_file(tmp_path / "illegal.movix"),
        )
        timeline.press_clip_body("clip-v1")
        timeline.move_drag_pointer_to_track(timeline.track_index("track-v3"))
        assert timeline.root._last_legal_target_track_id == "track-v3"
        # An incompatible Audio lane is a discrete illegal target.
        timeline.move_drag_pointer_to_track(timeline.track_index("track-a2"))
        assert timeline.root._last_legal_target_track_id == "track-v3"
        timeline.move_drag_pointer_to_track(timeline.track_index("track-v2"))
        assert timeline.root._last_legal_target_track_id == "track-v2"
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
        timeline.drag_clip_to_track(
            "clip-v1",
            target_track_index=timeline.track_index("track-v2"),
            delta_pixels=-10_000,
        )
        workspace.wait_for(
            lambda: _track_ids(session, "track-v2") == ("clip-v1",),
            description="clip-v1 to land on V2",
            observe=lambda: _track_ids(session, "track-v2"),
        )
        assert session.observe().project.timeline.get_item(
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


def test_semantic_locked_target_stays_on_original_without_mutation(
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
        assert timeline.root._last_legal_target_track_id == "track-v1"
        timeline.release_drag_pointer()
        assert session.observe().editing.history.entry_count == entry_count
        assert _track_ids(session, "track-v1") == ("clip-v1",)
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
        session.editing.execute(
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
