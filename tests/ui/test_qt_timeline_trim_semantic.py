"""Semantic Qt UI tests for atomic bidirectional Timeline trim."""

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

_PIXELS_PER_SECOND = 100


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


def _video_project_file(path: Path, *, with_neighbor: bool = False) -> Path:
    project = _base_project("Trim Video", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.insert_clip(
        "track-v1",
        video_clip(
            "clip-v1",
            "asset-1",
            "video-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(1),
            source_start=Time.seconds(1),
        ),
    )
    if with_neighbor:
        editor.insert_clip(
            "track-v1",
            video_clip(
                "clip-v2",
                "asset-1",
                "video-0",
                duration=Time.seconds(1),
                timeline_start=Time.seconds(4),
                source_start=Time.seconds(1),
            ),
        )
    return _write(path, project)


def _linked_project_file(
    path: Path,
    *,
    with_independent_audio: bool = False,
) -> Path:
    project = _base_project("Trim Linked", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.insert_clip(
        "track-v1",
        av_clip(
            "clip-v1",
            "asset-1",
            "video-0",
            "audio-0",
            duration=Time.seconds(2),
            timeline_start=Time.seconds(1),
            source_start=Time.seconds(1),
        ),
    )
    if with_independent_audio:
        editor.insert_clip(
            "track-v1",
            audio_clip(
                "clip-a2",
                "asset-1",
                "audio-0",
                duration=Time.seconds(1),
                timeline_start=Time.seconds(8),
                source_start=Time.seconds(1),
            ),
        )
    return _write(path, project)


def _audio_project_file(path: Path) -> Path:
    project = _base_project("Trim Audio", path)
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
            source_start=Time.seconds(1),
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


def _item(session: object, clip_id: str):
    return session.observe().project.timeline.get_clip(clip_id)


def _element(clip: object, kind: str):
    return next(element for element in clip.elements if element.kind.value == kind)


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
    timeline.use_horizontal_scale_1x()
    return workspace, timeline, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _expected_width(duration: Time) -> Fraction:
    return duration.to_fraction() * _PIXELS_PER_SECOND


def test_semantic_trim_end_inward_is_one_transaction(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "inward.movix"),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        playhead = timeline.playhead()
        scale = timeline.viewport_scale()

        timeline.trim_clip_end("clip-v1", -30)

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.duration
            == Time(51, 30),
            description="Trim end to land at 1.7s",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        after = session.observe()
        item = _item(session, "clip-v1")
        assert item.timeline_range == TimeRange(Time.seconds(1), Time(51, 30))
        # Trimming the end never changes the source start.
        assert _element(item, "video").source_range == TimeRange(Time.seconds(1), Time(51, 30))
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.state.is_dirty is True
        assert timeline.root._selected_clip_ids == ("clip-v1",)
        assert timeline.playhead() == playhead
        assert timeline.viewport_scale() == scale
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_start_inward_keeps_source_mapping(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "start.movix"),
        )

        timeline.trim_clip_start("clip-v1", 30)

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.start
            == Time(39, 30),
            description="Trim start to land at 1.3s",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        item = _item(session, "clip-v1")
        assert item.timeline_range == TimeRange(Time(39, 30), Time(51, 30))
        assert _element(item, "video").source_range == TimeRange(Time(39, 30), Time(51, 30))
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_start_outward_hard_stops_and_commits_boundary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "outward.movix"),
        )
        timeline.press_clip_edge("clip-v1", "start")
        # The pointer wants to move far past the provable source/zero boundary.
        timeline.move_drag_pointer(dx=-5000)
        # The single composite proposal hard-stops at Timeline zero, so its
        # width is end 3s minus start 0s.
        assert timeline.drag_overlay_geometries() == (
            ("clip-00000000", 0, _expected_width(Time.seconds(3))),
        )
        bounds = timeline.root._active_trim_bounds
        assert bounds is not None
        assert bounds.start_min == Time.zero()
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.start == Time.zero(),
            description="Trim start to hard-stop at Timeline zero",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        item = _item(session, "clip-v1")
        assert item.timeline_range == TimeRange(Time.zero(), Time.seconds(3))
        assert _element(item, "video").source_range == TimeRange(Time.zero(), Time.seconds(3))
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_release_only_beyond_boundary_uses_same_boundary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "release.movix"),
        )
        timeline.press_clip_edge("clip-v1", "end")
        # No intermediate move: the release alone crosses the source boundary.
        timeline.release_drag_pointer(dx=5000)

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.end
            == Time.seconds(20),
            description="Trim end to hard-stop at the source duration",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        item = _item(session, "clip-v1")
        assert item.timeline_range == TimeRange(Time.seconds(1), Time.seconds(19))
        assert _element(item, "video").source_range.end == Time.seconds(20)
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_multi_step_hard_stop_then_recovers(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "multi.movix"),
        )
        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(dx=5000)
        assert timeline.drag_overlay_geometries() == (
            ("clip-00000000", 100, _expected_width(Time.seconds(19))),
        )
        # Returning inside the legal interval resumes following the pointer.
        timeline.move_drag_pointer(dx=-5100)
        assert timeline.drag_overlay_geometries() == (
            ("clip-00000000", 100, _expected_width(Time.seconds(1))),
        )
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.duration
            == Time.seconds(1),
            description="Trim end to land at 2s",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        assert _item(session, "clip-v1").timeline_range == (
            TimeRange(Time.seconds(1), Time.seconds(1))
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_minimum_duration_hard_stop(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "minimum.movix"),
        )
        timeline.press_clip_edge("clip-v1", "start")
        timeline.move_drag_pointer(dx=5000)
        # The smallest legal Clip is one edit frame, never a zero-length Clip.
        assert timeline.drag_overlay_geometries() == (
            ("clip-00000000", Fraction(890, 3), _expected_width(Time(1, 30))),
        )
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.duration
            == Time(1, 30),
            description="Trim start to the one-frame minimum",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_collision_hard_stops_at_neighbor(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "collision.movix", with_neighbor=True),
        )
        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(dx=5000)
        # The following Clip at 4s is the nearest legal boundary.
        assert timeline.drag_overlay_geometries() == (
            ("clip-00000000", 100, _expected_width(Time.seconds(3))),
        )
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.duration
            == Time.seconds(3),
            description="Trim end to stop at the neighbor",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        assert _item(session, "clip-v1").timeline_range == (
            TimeRange(Time.seconds(1), Time.seconds(3))
        )
        # The neighbor never moves: trim is not ripple or roll.
        assert _item(session, "clip-v2").timeline_range == (
            TimeRange(Time.seconds(4), Time.seconds(1))
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_linked_trim_keeps_one_card_link_and_common_range(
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

        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(dx=-30)
        # A linked pair still projects exactly one composite card.
        assert len(timeline.drag_overlay_geometries()) == 1
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.duration
            == Time(51, 30),
            description="linked pair to trim to 1.7s",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        video = _item(session, "clip-v1")
        assert video.timeline_range == TimeRange(
            Time.seconds(1), Time(51, 30)
        )
        assert _element(video, "video").source_range == _element(
            video, "audio"
        ).source_range
        assert len(timeline.rendered_card_keys()) == 1
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_linked_trim_rejects_locked_companion_without_mutation(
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
                tmp_path / "linked-locked.movix",
                with_independent_audio=True,
            ),
        )
        timeline.toggle_track_lock(timeline.track_index("track-v1"))
        workspace.wait_for(
            lambda: session.observe().project.timeline.get_track(
                "track-v1"
            ).locked is True,
            description="M1 to become locked",
            observe=lambda: session.observe().project.timeline.get_track(
                "track-v1"
            ).locked,
        )
        before = session.observe()

        timeline.trim_clip_end("clip-v1", -30)
        qt_application.processEvents()

        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.project.timeline.get_clip("clip-v1").timeline_range == (
            before.project.timeline.get_clip("clip-v1").timeline_range
        )
        assert after.state.project_revision == before.state.project_revision
        assert timeline.root.has_active_drag is False
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_escape_cancel_and_undo_redo(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "cancel.movix"),
        )
        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(dx=-30)
        timeline.cancel_drag_with_escape()
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == 0
        assert timeline.root.has_active_drag is False
        assert _item(session, "clip-v1").timeline_range == (
            TimeRange(Time.seconds(1), Time.seconds(2))
        )

        timeline.trim_clip_end("clip-v1", -30)
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="trim commit",
        )
        timeline.click_undo()
        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.duration
            == Time.seconds(2),
            description="undo restores the full Clip",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        assert session.observe().state.is_dirty is False
        timeline.click_redo()
        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.duration
            == Time(51, 30),
            description="redo restores the trim",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_save_reopen_round_trip(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.core._project_codec import project_from_bytes
    from movix.ui.qt import WorkspaceWindow

    path = _linked_project_file(tmp_path / "save.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        timeline.trim_clip_end("clip-v1", -30)
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="trim commit before save",
        )
        assert session.observe().state.is_dirty is True

        window._actions["save"].trigger()
        qt_application.processEvents()
        assert session.observe().state.is_dirty is False

        context = ProjectDocumentContext(
            _flavor(),
            str(path.resolve()).replace("\\", "/"),
        )
        reopened = project_from_bytes(
            path.read_bytes(),
            source_context=context,
        )
        video = reopened.timeline.get_clip("clip-v1")
        assert video.timeline_range == TimeRange(Time.seconds(1), Time(51, 30))
        assert {element.kind.value for element in video.elements} == {
            "video",
            "audio",
        }
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_commit_refreshes_program_monitor_once(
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
        timeline.trim_clip_end("clip-v1", -30)
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="trim commit before refresh",
        )
        assert len(refresh_calls) == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_close_tab_cancels_without_late_commit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "close-first.movix"),
        )
        window.open_project(_audio_project_file(tmp_path / "close-second.movix"))
        qt_application.processEvents()
        second = workspace.timeline()
        second_session = _current_session(window)
        second.press_clip_edge("clip-a1", "end")
        second.move_drag_pointer(dx=-30)

        workspace.close_tab(1)
        qt_application.processEvents()

        assert window.workspace.observe().tabs[0].tab_id
        closed_state = second_session.observe()
        assert closed_state.editing.history.entry_count == 0
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_stale_revision_rejects_without_mutation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.core import ProgramCanvas, ProgramSettings
    from movix.editing import ProjectEditRequest
    from movix.editing.project_edits import ReplaceProgramSettingsEdit
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "stale.movix"),
        )
        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(dx=-30)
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
        after = session.observe()
        assert after.editing.history.entry_count == 1
        assert _item(session, "clip-v1").timeline_range == (
            TimeRange(Time.seconds(1), Time.seconds(2))
        )
        assert timeline.root.has_active_drag is False
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_tab_switch_cancels_without_late_commit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "first.movix"),
        )
        window.open_project(_audio_project_file(tmp_path / "second.movix"))
        second = workspace.timeline()
        second_session = _current_session(window)
        second.press_clip_edge("clip-a1", "end")
        second.move_drag_pointer(dx=-30)

        state = window.workspace.observe()
        first_tab = next(tab for tab in state.tabs if not tab.is_current)
        window.tab_widget.setCurrentWidget(
            window._tabs_by_id[first_tab.tab_id].page
        )
        qt_application.processEvents()

        assert second_session.observe().editing.history.entry_count == 0
        assert _item(second_session, "clip-a1").timeline_range == (
            TimeRange(Time.seconds(1), Time.seconds(2))
        )
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)
