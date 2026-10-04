"""Semantic Qt UI tests for Snap integration with atomic Timeline trim."""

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
from movix.core._project_codec import project_to_bytes

from tests.ui.support.composite import av_clip, video_clip

_PIXELS_PER_SECOND = 100
# The default per-tab viewport spans about 120 seconds, so one frame maps to far
# less than a logical pixel and a right-click cannot place an exact-frame
# marker. A test that drives an exact-frame trim first establishes an
# expressible density through the real Zoom In tool instead of assuming the
# retired 1x default.
_MIN_SCALE = 1.2
_MARKER_TIME = Time.seconds(Fraction(38, 25))


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _base_project(name: str, path: Path) -> Project:
    project = Project.create(
        name=name,
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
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
    project = _base_project("Snap Trim Video", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.insert_clip(
        "track-v1",
        video_clip(
            "clip-v1",
            "asset-1",
            "video-0",
            duration=Time.seconds(1),
            timeline_start=Time.seconds(1),
            source_start=Time.seconds(1),
        ),
    )
    return _write(path, project)


def _linked_project_file(path: Path) -> Path:
    project = _base_project("Snap Trim Linked", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.insert_clip(
        "track-v1",
        av_clip(
            "clip-v1",
            "asset-1",
            "video-0",
            "audio-0",
            duration=Time.seconds(1),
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
    return workspace, timeline, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _prepare_precise_density(timeline: object) -> None:
    """Establish an expressible density through the real toolbar control."""

    timeline.zoom_in_until_scale_at_least(_MIN_SCALE)


def _window_pixels_for_seconds(timeline: object, seconds: object) -> float:
    """Window-pixel pointer delta for one exact time span."""

    return timeline.window_pixels_for_seconds(seconds)


def _add_marker(workspace: object, timeline: object, session: object) -> str:
    timeline.open_ruler_marker_menu(
        content_pixels=float(_MARKER_TIME.to_fraction() * _PIXELS_PER_SECOND)
    )
    timeline.click_marker_action("add_here")
    workspace.wait_for(
        lambda: len(session.observe().project.sequence.markers) == 1,
        description="one snap marker added",
        observe=lambda: len(session.observe().project.sequence.markers),
    )
    marker = session.observe().project.sequence.markers[0]
    assert marker.time == _MARKER_TIME
    workspace.wait_for(
        lambda: timeline.rendered_marker_ids() == (marker.id,),
        description="snap marker rendered",
        observe=timeline.rendered_marker_ids,
    )
    return marker.id


def _open_with_marker(
    window: object,
    application: object,
    path: Path,
):
    workspace, timeline, session = _open(window, application, path)
    # Place the marker and drive the trim at a density that can express an exact
    # frame, not the retired 1x default.
    _prepare_precise_density(timeline)
    _add_marker(workspace, timeline, session)
    return workspace, timeline, session


def test_semantic_trim_end_snaps_to_marker_and_commits_once(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open_with_marker(
            window,
            qt_application,
            _video_project_file(tmp_path / "marker-snap.movix"),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        playhead = timeline.playhead()
        scale = timeline.viewport_scale()
        history_before = before.editing.history.entry_count

        timeline.toggle_snap()
        assert timeline.snap_enabled() is True
        # Toggling Snap never touches Project, history, dirty or revision.
        toggled = session.observe()
        assert toggled.editing.history.entry_count == history_before
        assert toggled.state.is_dirty is before.state.is_dirty
        assert toggled.state.project_revision == before.state.project_revision

        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(
            dx=-_window_pixels_for_seconds(timeline, 0.45)
        )
        assert timeline.snap_feedback()["kind"] == "marker"
        assert timeline.snap_feedback()["edge"] == "trim_end"
        assert timeline.snap_feedback()["x"] == pytest.approx(152.0)
        assert timeline.rendered_snap_edge() == "trim_end"
        assert timeline.drag_overlay_geometries() == (
            (
                "clip-00000000",
                100,
                _MARKER_TIME.to_fraction() * _PIXELS_PER_SECOND - 100,
            ),
        )
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.end
            == _MARKER_TIME,
            description="Trim end to snap on the marker",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        after = session.observe()
        item = _item(session, "clip-v1")
        assert item.timeline_range == TimeRange(
            Time.seconds(1), _MARKER_TIME - Time.seconds(1)
        )
        assert _element(item, "video").source_range == TimeRange(
            Time.seconds(1), _MARKER_TIME - Time.seconds(1)
        )
        assert after.editing.history.entry_count == history_before + 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.state.is_dirty is True
        assert timeline.root._selected_clip_ids == ("clip-v1",)
        assert timeline.playhead() == playhead
        assert timeline.viewport_scale() == scale
        assert timeline.root.has_active_drag is False
        assert timeline.snap_feedback() == {}
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_start_snaps_to_sequence_start(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _video_project_file(tmp_path / "start-snap.movix"),
        )
        timeline.toggle_snap()
        assert timeline.snap_enabled() is True

        timeline.press_clip_edge("clip-v1", "start")
        timeline.move_drag_pointer(dx=-97)
        # The default playhead sits on the sequence origin and outranks the
        # sequence-start guide; both resolve to the same exact time.
        assert timeline.snap_feedback()["kind"] in {
            "playhead",
            "sequence_start",
        }
        assert timeline.snap_feedback()["x"] == pytest.approx(0.0)
        assert timeline.snap_feedback()["edge"] == "trim_start"
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.start
            == Time.zero(),
            description="Trim start to snap on the sequence start",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        item = _item(session, "clip-v1")
        assert item.timeline_range == TimeRange(Time.zero(), Time.seconds(2))
        assert _element(item, "video").source_range == TimeRange(
            Time.zero(), Time.seconds(2)
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_linked_av_trim_snaps_common_and_commits_atomically(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open_with_marker(
            window,
            qt_application,
            _linked_project_file(tmp_path / "linked-snap.movix"),
        )
        assert len(timeline.rendered_card_keys()) == 1
        timeline.toggle_snap()

        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(
            dx=-_window_pixels_for_seconds(timeline, 0.45)
        )
        assert timeline.snap_feedback()["kind"] == "marker"
        assert timeline.snap_feedback()["edge"] == "trim_end"
        assert len(timeline.drag_overlay_geometries()) == 1
        timeline.release_drag_pointer()

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.end
            == _MARKER_TIME,
            description="linked pair to snap on the marker",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        video = _item(session, "clip-v1")
        video_element = _element(video, "video")
        audio_element = _element(video, "audio")
        assert video.timeline_range == TimeRange(
            Time.seconds(1), _MARKER_TIME - Time.seconds(1)
        )
        assert video_element.source_range == audio_element.source_range
        assert len(timeline.rendered_card_keys()) == 1
        assert session.observe().editing.history.entry_count == 2
    finally:
        _dispose(window, qt_application)


def test_semantic_snap_modifier_inverts_and_releases(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open_with_marker(
            window,
            qt_application,
            _video_project_file(tmp_path / "modifier.movix"),
        )
        before = session.observe()
        history_before = before.editing.history.entry_count
        # Snap is off by default; holding the modifier turns it on.
        timeline.hold_snap_override()
        assert timeline.snap_inverted() is True
        assert timeline.snap_enabled() is False
        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(
            dx=-_window_pixels_for_seconds(timeline, 0.45)
        )
        assert timeline.snap_feedback()["kind"] == "marker"
        timeline.release_drag_pointer()
        timeline.release_snap_override()
        assert timeline.snap_inverted() is False
        assert timeline.snap_enabled() is False

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.end
            == _MARKER_TIME,
            description="modifier-inverted trim snaps on the marker",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        assert session.observe().editing.history.entry_count == history_before + 1

        # Snap on; holding the modifier turns it off for the gesture.
        timeline.toggle_snap()
        timeline.hold_snap_override()
        assert timeline.snap_enabled() is True
        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(
            dx=-_window_pixels_for_seconds(timeline, 0.45)
        )
        assert timeline.snap_feedback() == {}
        timeline.cancel_drag_with_escape()
        timeline.release_snap_override()
        assert timeline.snap_enabled() is True
        assert session.observe().editing.history.entry_count == history_before + 1
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_snap_noop_and_escape_add_no_history(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open_with_marker(
            window,
            qt_application,
            _video_project_file(tmp_path / "noop.movix"),
        )
        timeline.toggle_snap()
        before = session.observe()

        # Boundary already at the pointer: no shape and no transaction.
        timeline.press_clip_edge("clip-v1", "end")
        timeline.release_drag_pointer()
        qt_application.processEvents()
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert timeline.root.has_active_drag is False

        # Escape clears transient feedback and commits nothing.
        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(
            dx=-_window_pixels_for_seconds(timeline, 0.45)
        )
        assert timeline.snap_feedback()["kind"] == "marker"
        timeline.cancel_drag_with_escape()
        assert timeline.snap_feedback() == {}
        assert timeline.root.has_active_drag is False
        after = session.observe()
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.project.timeline.get_clip("clip-v1").timeline_range == (
            before.project.timeline.get_clip("clip-v1").timeline_range
        )
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_snap_stale_revision_rejects_without_mutation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.core import ProgramCanvas, ProgramSettings
    from movix.editing import ProjectEditRequest
    from movix.editing.project_edits import ReplaceProgramSettingsEdit
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open_with_marker(
            window,
            qt_application,
            _video_project_file(tmp_path / "stale-snap.movix"),
        )
        timeline.toggle_snap()
        before = session.observe()
        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(
            dx=-_window_pixels_for_seconds(timeline, 0.45)
        )
        assert timeline.snap_feedback()["kind"] == "marker"
        observation = session.observe()
        competing = session.editing.execute(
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
        assert competing.status.value == "committed"
        timeline.release_drag_pointer()
        qt_application.processEvents()
        after = session.observe()
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        assert _item(session, "clip-v1").timeline_range == (
            TimeRange(Time.seconds(1), Time.seconds(1))
        )
        assert timeline.snap_feedback() == {}
        assert timeline.root.has_active_drag is False
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_snap_tab_switch_and_close_cancel(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open_with_marker(
            window,
            qt_application,
            _video_project_file(tmp_path / "tab-first.movix"),
        )
        window.open_project(_video_project_file(tmp_path / "tab-second.movix"))
        qt_application.processEvents()
        second = workspace.timeline()
        workspace.wait_for(
            lambda: second.visible_track_count() >= 1,
            description="second tab tracks to appear",
            observe=second.visible_track_count,
        )
        second_session = _current_session(window)
        _prepare_precise_density(second)
        second.toggle_snap()
        second.press_clip_edge("clip-v1", "end")
        second.move_drag_pointer(
            dx=-_window_pixels_for_seconds(second, 0.45)
        )
        assert second.snap_feedback() == {}

        index = next(
            index
            for index, tab in enumerate(window.workspace.observe().tabs)
            if not tab.is_current
        )
        window.tab_widget.setCurrentIndex(index)
        qt_application.processEvents()
        assert second_session.observe().editing.history.entry_count == 0
        assert _item(second_session, "clip-v1").timeline_range == (
            TimeRange(Time.seconds(1), Time.seconds(1))
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_snap_close_tab_cancels_without_late_commit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open_with_marker(
            window,
            qt_application,
            _video_project_file(tmp_path / "close-first.movix"),
        )
        window.open_project(_linked_project_file(tmp_path / "close-second.movix"))
        qt_application.processEvents()
        second = workspace.timeline()
        workspace.wait_for(
            lambda: second.visible_track_count() >= 1,
            description="second tab tracks to appear",
            observe=second.visible_track_count,
        )
        second_session = _current_session(window)
        _prepare_precise_density(second)
        second.toggle_snap()
        second.press_clip_edge("clip-v1", "end")
        second.move_drag_pointer(
            dx=-_window_pixels_for_seconds(second, 0.45)
        )

        workspace.close_tab(1)
        qt_application.processEvents()
        assert second_session.observe().editing.history.entry_count == 0
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_trim_snap_undo_redo_save_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.core._project_codec import project_from_bytes
    from movix.ui.qt import WorkspaceWindow

    path = _video_project_file(tmp_path / "round-trip.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open_with_marker(
            window,
            qt_application,
            path,
        )
        timeline.toggle_snap()
        history_before = session.observe().editing.history.entry_count
        timeline.press_clip_edge("clip-v1", "end")
        timeline.move_drag_pointer(
            dx=-_window_pixels_for_seconds(timeline, 0.45)
        )
        timeline.release_drag_pointer()
        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.end
            == _MARKER_TIME,
            description="snap trim commit before undo",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        assert session.observe().editing.history.entry_count == history_before + 1

        timeline.click_undo()
        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.end
            == Time.seconds(2),
            description="undo restores the full trim",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.end
            == _MARKER_TIME,
            description="redo restores the snapped trim",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )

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
        assert reopened.timeline.get_clip("clip-v1").timeline_range == (
            TimeRange(Time.seconds(1), _MARKER_TIME - Time.seconds(1))
        )
    finally:
        _dispose(window, qt_application)
