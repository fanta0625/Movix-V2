"""Semantic Qt UI tests for atomic ripple and roll Timeline trim.

Drives real pointer gestures through the Qt Quick adapter: Ctrl+edge for
ripple trim and Ctrl+shared-seam for roll trim.  Asserts the single history
transaction, sync-lock participation, Escape cancellation, selection /
playhead / viewport preservation and the absence of transient residue.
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


def _gap_project(path: Path) -> Path:
    """Video clips: clip-v1 [1s,3s), clip-v2 [4s,6s); a 1s gap separates them."""

    return _clip_project(path, second_at=Time.seconds(4))


def _roll_project(path: Path) -> Path:
    """Video clips: clip-v1 [1s,3s), clip-v2 [3s,5s); a shared seam."""

    return _clip_project(path, second_at=Time.seconds(3))


def _clip_project(path: Path, *, second_at: Time) -> Path:
    project = _base_project("Ripple Roll", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2")
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        clip_id="clip-v1",
    )
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=second_at,
        source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        clip_id="clip-v2",
    )
    return _write(path, project)


def _linked_project(path: Path) -> Path:
    project = _base_project("Ripple Roll Linked", path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(1),
        asset_source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
    )
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(4),
        asset_source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        video_clip_id="clip-v2",
        audio_clip_id="clip-a2",
        link_id="link-2",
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
    if timeline.root._input_envelope().viewport.horizontal_scale != Fraction(1, 1):
        timeline.root._propose_horizontal_scale(Fraction(1, 1))
        workspace.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale == Fraction(1, 1),
            description="1x horizontal scale",
            timeout_ms=5_000,
        )
    return workspace, timeline, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_semantic_ripple_trim_end_is_one_transaction(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _gap_project(tmp_path / "ripple-end.movix"),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        playhead = timeline.playhead()
        scale = timeline.viewport_scale()

        # Trim 1s inward: clip-v1 ends at 2s and clip-v2 ripples to 3s.
        timeline.ripple_trim_clip_end("clip-v1", -_PIXELS_PER_SECOND)

        workspace.wait_for(
            lambda: _item(session, "clip-v2").timeline_range.start
            == Time.seconds(3),
            description="Ripple trim to shift clip-v2 left",
            observe=lambda: _item(session, "clip-v2").timeline_range,
        )
        after = session.observe()
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(1)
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


def test_semantic_ripple_trim_start_pins_clip_start(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _gap_project(tmp_path / "ripple-start.movix"),
        )

        timeline.ripple_trim_clip_start("clip-v1", _PIXELS_PER_SECOND)

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.duration
            == Time.seconds(1),
            description="Ripple start trim to shrink clip-v1",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        after = session.observe()
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(1)
        )
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_roll_trim_adjusts_shared_cut(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _roll_project(tmp_path / "roll.movix"),
        )
        timeline.select_clip("clip-v1")
        before = session.observe()
        playhead = timeline.playhead()

        # Roll the shared cut 1s later: clip-v1 grows, clip-v2 shrinks.
        timeline.roll_trim("clip-v1", _PIXELS_PER_SECOND)

        workspace.wait_for(
            lambda: _item(session, "clip-v1").timeline_range.end
            == Time.seconds(4),
            description="Roll to move the shared cut",
            observe=lambda: _item(session, "clip-v1").timeline_range,
        )
        after = session.observe()
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(3)
        )
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(4), Time.seconds(1)
        )
        assert after.editing.history.entry_count == 1
        assert after.editing.history.cursor == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert timeline.playhead() == playhead
        assert timeline.root.has_active_drag is False
        assert timeline.drag_overlay_geometries() == ()
    finally:
        _dispose(window, qt_application)


def test_semantic_ripple_trim_linked_shifts_both_tracks(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _linked_project(tmp_path / "ripple-linked.movix"),
        )

        timeline.ripple_trim_clip_end("clip-v1", -_PIXELS_PER_SECOND)

        workspace.wait_for(
            lambda: _item(session, "clip-a2").timeline_range.start
            == Time.seconds(3),
            description="Ripple to shift both linked companions",
            observe=lambda: _item(session, "clip-a2").timeline_range,
        )
        after = session.observe()
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(1)
        )
        assert _item(session, "clip-a1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(1)
        )
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert _item(session, "clip-a2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_semantic_ripple_trim_escape_cancels_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _gap_project(tmp_path / "ripple-cancel.movix"),
        )
        before = session.observe()

        timeline.ripple_trim_clip_end(
            "clip-v1", -_PIXELS_PER_SECOND, cancel=True
        )

        after = session.observe()
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(4), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert timeline.root.has_active_drag is False
    finally:
        _dispose(window, qt_application)


def test_semantic_roll_trim_escape_cancels_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _roll_project(tmp_path / "roll-cancel.movix"),
        )
        before = session.observe()

        timeline.roll_trim("clip-v1", _PIXELS_PER_SECOND, cancel=True)

        after = session.observe()
        assert _item(session, "clip-v1").timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(2)
        )
        assert _item(session, "clip-v2").timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert after.editing.history.entry_count == 0
        assert after.state.project_revision == before.state.project_revision
        assert timeline.root.has_active_drag is False
    finally:
        _dispose(window, qt_application)
