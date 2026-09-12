"""Semantic Qt UI tests for atomic slip and slide Timeline gestures.

Drives real pointer gestures through the Qt Quick adapter: Ctrl+body for slip
and Ctrl+Shift+body for slide.  Asserts source-window movement, neighbour
absorption, one history transaction, linked A/V atomicity and Escape
cancellation with zero side effects.
"""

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
    path.write_bytes(target_project_to_v04_bytes(project, target_context=context))
    return path


def _slide_project(path: Path) -> Path:
    """Video clips: [1s,3s), [3s,5s), [5s,7s) with source handles."""

    project = _base_project("Slip Slide", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
        clip_id="clip-v1",
    )
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(3),
        source_range=TimeRange(Time.seconds(8), Time.seconds(2)),
        clip_id="clip-v2",
    )
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(5),
        source_range=TimeRange(Time.seconds(12), Time.seconds(2)),
        clip_id="clip-v3",
    )
    return _write(path, project)


def _linked_project(path: Path) -> Path:
    project = _base_project("Slip Slide Linked", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    for index, at in enumerate(
        (Time.seconds(1), Time.seconds(3), Time.seconds(5)),
        start=1,
    ):
        editor.insert_linked_av_clips(
            video_track_id="track-v1",
            audio_track_id="track-a1",
            asset_id="asset-1",
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=at,
            asset_source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
            video_clip_id=f"clip-v{index}",
            audio_clip_id=f"clip-a{index}",
            link_id=f"link-{index}",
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
    return session.observe().project.timeline.get_item(clip_id)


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


def test_semantic_slip_shifts_source_window_only(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slip.movix"),
        )
        before = session.observe()
        playhead = timeline.playhead()
        scale = timeline.viewport_scale()

        # Ctrl+body drag right by 1s moves the source window, not the card.
        timeline.slip_clip("clip-v1", _PIXELS_PER_SECOND)

        workspace.wait_for(
            lambda: _item(session, "clip-v1").source_range.start
            == Time.seconds(3),
            description="Slip to move the source window",
            observe=lambda: _item(session, "clip-v1").source_range,
        )
        after = session.observe()
        assert _item(session, "clip-v1").source_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.state.is_dirty is True
        assert timeline.playhead() == playhead
        assert timeline.viewport_scale() == scale
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_slide_moves_card_and_adjusts_neighbours(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slide.movix"),
        )
        before = session.observe()
        playhead = timeline.playhead()

        # Ctrl+Shift+body drag right by 1s.
        timeline.slide_clip("clip-v2", _PIXELS_PER_SECOND)

        workspace.wait_for(
            lambda: _item(session, "clip-v3").timeline_range.start
            == Time.seconds(6),
            description="Slide to move the card and both neighbours",
            observe=lambda: _item(session, "clip-v3").timeline_range,
        )
        after = session.observe()
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(3)
        )
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(4), Time.seconds(2)
        )
        assert _item(session, "clip-v3").timeline_range == TimeRange(
            Time.seconds(6), Time.seconds(1)
        )
        # Program end is unchanged.
        assert _item(session, "clip-v3").timeline_range.end == Time.seconds(7)
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert timeline.playhead() == playhead
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_slip_linked_keeps_common_program_range(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project(tmp_path / "slip-linked.movix"),
        )

        timeline.slip_clip("clip-v1", _PIXELS_PER_SECOND)

        workspace.wait_for(
            lambda: _item(session, "clip-a1").source_range.start
            == Time.seconds(3),
            description="Slip to shift both linked source windows",
            observe=lambda: _item(session, "clip-a1").source_range,
        )
        after = session.observe()
        assert _item(session, "clip-v1").source_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert _item(session, "clip-a1").source_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert _item(session, "clip-a1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_slide_linked_adjusts_all_pair_members(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project(tmp_path / "slide-linked.movix"),
        )

        timeline.slide_clip("clip-v2", _PIXELS_PER_SECOND)

        workspace.wait_for(
            lambda: _item(session, "clip-v3").timeline_range.start
            == Time.seconds(6),
            description="Slide to move the linked card and neighbours",
            observe=lambda: _item(session, "clip-v3").timeline_range,
        )
        after = session.observe()
        # Middle pair moved; left pair extended; right pair trimmed on both tracks.
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(4), Time.seconds(2)
        )
        assert _item(session, "clip-a2").timeline_range == TimeRange(
            Time.seconds(4), Time.seconds(2)
        )
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(3)
        )
        assert _item(session, "clip-a1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(3)
        )
        assert _item(session, "clip-v3").timeline_range == TimeRange(
            Time.seconds(6), Time.seconds(1)
        )
        assert _item(session, "clip-a3").timeline_range == TimeRange(
            Time.seconds(6), Time.seconds(1)
        )
        assert after.editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_slip_escape_cancels_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slip-cancel.movix"),
        )
        before = session.observe()

        timeline.slip_clip(
            "clip-v1",
            _PIXELS_PER_SECOND,
            cancel=True,
        )

        after = session.observe()
        assert _item(session, "clip-v1").source_range == TimeRange(
            Time.seconds(2), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_slide_escape_cancels_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slide-cancel.movix"),
        )
        before = session.observe()

        timeline.slide_clip(
            "clip-v2",
            _PIXELS_PER_SECOND,
            cancel=True,
        )

        after = session.observe()
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert _item(session, "clip-v3").timeline_range == TimeRange(
            Time.seconds(5), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert timeline.root.has_active_drag is False
    finally:
        _dispose(window, qt_application)


def test_semantic_slide_at_sequence_start_rejects_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "slide-reject.movix"),
        )
        before = session.observe()

        # clip-v1 has no adjacent left Clip, so the slide binding is not
        # offered and the gesture must not mutate the Project.
        timeline.slide_clip("clip-v1", _PIXELS_PER_SECOND)

        after = session.observe()
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert timeline.root.has_active_drag is False
    finally:
        _dispose(window, qt_application)


def test_semantic_slip_tab_isolation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "first.movix"),
        )
        window.open_project(_slide_project(tmp_path / "second.movix"))
        second = workspace.timeline()
        workspace.wait_for(
            lambda: second.visible_track_count() >= 1,
            description="second tab tracks to appear",
            observe=second.visible_track_count,
        )
        second_session = _current_session(window)

        second.slip_clip("clip-v1", _PIXELS_PER_SECOND)
        workspace.wait_for(
            lambda: second_session.observe().editing.history.entry_count == 1,
            description="slip commit in the second tab",
        )

        # The other tab keeps its own Project, history and source window.
        assert session.observe().editing.history.entry_count == 0
        assert _item(session, "clip-v1").source_range == TimeRange(
            Time.seconds(2), Time.seconds(2)
        )
        assert second_session.observe().state.project_revision >= 1
    finally:
        _dispose(window, qt_application)


def test_semantic_slide_tab_switch_cancels_without_late_commit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _slide_project(tmp_path / "switch-first.movix"),
        )
        window.open_project(_slide_project(tmp_path / "switch-second.movix"))
        second = workspace.timeline()
        second_session = _current_session(window)

        second.press_advanced_body("clip-v2", slide=True)
        second.move_drag_pointer(dx=_PIXELS_PER_SECOND)

        state = window.workspace.observe()
        first_tab = next(tab for tab in state.tabs if not tab.is_current)
        window.tab_widget.setCurrentWidget(
            window._tabs_by_id[first_tab.tab_id].page
        )
        qt_application.processEvents()

        assert second_session.observe().editing.history.entry_count == 0
        assert _item(second_session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_semantic_slip_survives_save_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.core import target_project_from_v04_bytes
    from movix.ui.qt import WorkspaceWindow

    path = _slide_project(tmp_path / "slip-save.movix")
    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(window, qt_application, path)
        timeline.slip_clip("clip-v1", _PIXELS_PER_SECOND)
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="slip commit before save",
        )
        assert session.observe().state.is_dirty is True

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
        assert reopened.timeline.get_item("clip-v1").source_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert reopened.timeline.get_item("clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
    finally:
        _dispose(window, qt_application)
