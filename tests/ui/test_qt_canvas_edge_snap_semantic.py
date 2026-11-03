"""Program canvas edge snapping on the real Workspace (Effects Contract §3.7.4).

Owner: ``movix.ui.qt``. These tests drive the formal Workspace Program canvas
with real pointer, keyboard and command events through the semantic Drivers:

* a single selected video Clip that drags one visible boundary close to a
  canvas edge snaps exactly onto it, shows exactly one guide on that canvas
  edge, and commits one ordinary Transform transaction;
* the same drag keeps its raw pointer candidate when no boundary is close
  enough, so there is no fallback correction;
* Escape discards the gesture and its guides with zero side effects;
* a locked Track still refuses the commit with no Project change;
* the snapped Transform survives Save/Reopen and Undo/Redo.

Offscreen passing is regression evidence only, not physical GUI/DPI acceptance.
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

from movix.core import (  # noqa: E402
    Clip,
    ClipCompositing,
    ClipTransform,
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
    VideoDisplayTransform,
    VideoStream,
)
from movix.core._clip import VideoElement  # noqa: E402
from movix.core._project_codec import project_to_bytes  # noqa: E402
from tests.preflight.expected_media_support import (  # noqa: E402
    expected_media_baseline,
)

_EDIT_RATE = FrameRate(25)
_CANVAS = (1_920, 1_080)
_CLIP_ID = "clip-snap"
#: The picture is 90% of the canvas, so its visible boundaries start 96 display
#: pixels (48 canvas display units either side) away from the canvas edges.
_SCALE = Fraction(9, 10)
#: Exact left-edge alignment for that picture: 960 - 960 * 9/10 = 96.
_ALIGNED_POSITION_X = Fraction(-96)
_ALIGNED_POSITION_Y = Fraction(-54)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _project(path: Path, *, locked: bool = False) -> Path:
    project = Project.create(
        name="Canvas edge snap",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(_CANVAS[0], _CANVAS[1], Fraction(1, 1)),
        ),
    )
    media_path = path.parent / "clip.mov"
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media_path.resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(1),
                frame_rate=_EDIT_RATE,
                display_transform=VideoDisplayTransform(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        expected_media_baseline=expected_media_baseline(),
        confirmed_stream_ids=("video-0",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-v1")
    element = VideoElement(
        f"{_CLIP_ID}-element",
        "asset-1",
        "video-0",
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.zero(), Time.seconds(1)),
    )
    editor.insert_clip(
        "track-v1",
        Clip(
            id=_CLIP_ID,
            name=_CLIP_ID,
            timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
            elements=(element,),
            primary_element_id=element.id,
            compositing=ClipCompositing(
                transform=ClipTransform(scale=_SCALE)
            ),
        ),
    )
    if locked:
        editor.set_track_locked("track-v1", True)
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _transform(session: object) -> ClipTransform:
    clip = session.observe().project.timeline.get_clip(_CLIP_ID)
    assert clip.compositing is not None
    return clip.compositing.transform


def _open(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    timeline.select_clip(_CLIP_ID)
    preview = workspace.preview()
    workspace.wait_for(
        lambda: preview.composition_frame_visible(),
        description="composition frame for the selected Clip",
        observe=preview.composition_frame_visible,
    )
    return window, workspace, timeline, _current_session(window), preview


def _close(window: object, application: object) -> None:
    from tests.ui.support.semantic import close_workspace_preview_runtimes

    close_workspace_preview_runtimes(window)
    window.hide()
    window.deleteLater()
    application.processEvents()


def _press_for_left_alignment(preview: object) -> tuple[float, float]:
    """Press the picture centre and return the snapped pointer position.

    The pointer is moved so the visible left boundary lands five logical pixels
    from the canvas left edge, which is inside the eight pixel enter distance.
    """

    points = preview.composition_frame_points()
    rect = preview.canvas_rect()
    assert len(points) == 4
    frame_left = min(point[0] for point in points)
    center = (
        sum(point[0] for point in points) / len(points),
        sum(point[1] for point in points) / len(points),
    )
    display_scale = rect.width() / float(_CANVAS[0])
    dx = (float(rect.left()) - frame_left) + 5.0
    preview.press_canvas_point(*center)
    preview.move_canvas_pointer(center[0] + dx, center[1])
    assert display_scale > 0
    return center[0] + dx, center[1]


def test_snapped_drag_commits_one_transform_with_one_undo(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_edge_snap.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        baseline = session.observe()
        release_x, release_y = _press_for_left_alignment(preview)

        # The drag itself only moves a presentation draft and its guide.
        assert preview.is_dragging_composition() is True
        assert preview.canvas_snap_edges() == ("left",)
        assert len(preview.canvas_snap_guide_lines()) == 1
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing

        preview.release_canvas_pointer(release_x, release_y)
        workspace.wait_for(
            lambda: _transform(session) != baseline.project.timeline.get_clip(
                _CLIP_ID
            ).compositing.transform,
            description="the snapped drag to commit",
            observe=lambda: _transform(session),
        )
        assert preview.canvas_snap_edges() == ()
        assert preview.canvas_snap_guide_lines() == ()
        after = session.observe()
        assert after.state.project_revision == (
            baseline.state.project_revision + 1
        )
        assert after.editing.history.entry_count == 1
        committed = _transform(session)
        # The visible left boundary is exactly the canvas left edge, and only
        # the position moved: scale, rotation and mirror are untouched.
        assert abs(
            committed.position_x - _ALIGNED_POSITION_X
        ) <= Fraction(1, 100)
        assert committed.scale == _SCALE
        assert committed.rotation_degrees_cw == Fraction(0)
        assert committed.mirror_horizontal is False

        # One Undo restores the accepted Transform, one Redo re-applies it.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _transform(session).position_x == Fraction(0),
            description="one Undo to restore the Transform",
            observe=lambda: _transform(session).position_x,
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _transform(session) == committed,
            description="one Redo to re-apply the snapped Transform",
            observe=lambda: _transform(session),
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        _close(window, qt_application)


def test_drag_outside_the_threshold_keeps_the_pointer_candidate(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_edge_no_snap.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        baseline = session.observe()
        points = preview.composition_frame_points()
        rect = preview.canvas_rect()
        center = (
            sum(point[0] for point in points) / len(points),
            sum(point[1] for point in points) / len(points),
        )
        frame_left = min(point[0] for point in points)
        # Twenty logical pixels outside the canvas left edge: no candidate.
        dx = (float(rect.left()) - frame_left) + 20.0
        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + dx, center[1])
        assert preview.canvas_snap_edges() == ()
        assert preview.canvas_snap_guide_lines() == ()
        preview.release_canvas_pointer(center[0] + dx, center[1])
        workspace.wait_for(
            lambda: session.observe().state.project_revision
            == baseline.state.project_revision + 1,
            description="the unsnapped drag to commit",
        )
        # The committed position is the plain pointer delta, not a correction.
        display_scale = rect.width() / float(_CANVAS[0])
        expected = Fraction(dx / display_scale).limit_denominator(1_000)
        assert abs(_transform(session).position_x - expected) <= Fraction(2)
    finally:
        _close(window, qt_application)


def test_escape_clears_the_guides_with_zero_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_edge_escape.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        baseline = session.observe()
        _press_for_left_alignment(preview)
        assert preview.canvas_snap_edges()
        preview.escape_composition_drag()
        assert preview.is_dragging_composition() is False
        assert preview.canvas_snap_edges() == ()
        assert preview.canvas_snap_guide_lines() == ()
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing
    finally:
        _close(window, qt_application)


def test_locked_track_refuses_the_snapped_commit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_edge_locked.movix", locked=True)
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        baseline = session.observe()
        release_x, release_y = _press_for_left_alignment(preview)
        preview.release_canvas_pointer(release_x, release_y)
        # The commit is refused by the existing locked-Track rule: no snap can
        # bypass it, and nothing reaches the Project, history, dirty or
        # revision.
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing
        assert _transform(session).position_x == Fraction(0)
    finally:
        _close(window, qt_application)


def test_snapped_transform_survives_save_and_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_edge_save.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        release_x, release_y = _press_for_left_alignment(preview)
        preview.release_canvas_pointer(release_x, release_y)
        workspace.wait_for(
            lambda: _transform(session).position_x != Fraction(0),
            description="the snapped drag to commit before saving",
            observe=lambda: _transform(session).position_x,
        )
        saved = _transform(session)
        workspace.save_current_project()
        workspace.wait_for(
            lambda: not session.observe().state.is_dirty,
            description="the snapped Transform to be saved",
        )

        reopened = WorkspaceWindow()
        try:
            assert reopened.open_project(path) is not None
            reopened.resize(1_920, 1_080)
            reopened.show()
            qt_application.processEvents()
            project = _current_session(reopened).observe().project
            compositing = project.timeline.get_clip(_CLIP_ID).compositing
            assert compositing is not None
            assert compositing.transform == saved
        finally:
            reopened.close()
    finally:
        _close(window, qt_application)


def test_corner_scale_drag_snaps_with_uniform_scale(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_edge_snap_scale.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        baseline = session.observe()
        before = _transform(session)
        points = preview.composition_frame_points()
        rect = preview.canvas_rect()
        assert len(points) == 4
        center = (
            sum(point[0] for point in points) / len(points),
            sum(point[1] for point in points) / len(points),
        )
        frame_left = min(point[0] for point in points)
        corner = points[2]
        # The factor that puts the visible left boundary four logical pixels
        # from the canvas left edge while scaling about the unchanged centre.
        factor = (center[0] - float(rect.left()) - 4.0) / (
            center[0] - frame_left
        )
        assert factor > 1.0
        target = (
            center[0] + (corner[0] - center[0]) * factor,
            center[1] + (corner[1] - center[1]) * factor,
        )
        preview.press_canvas_point(corner[0], corner[1])
        preview.move_canvas_pointer(*target)
        assert preview.is_dragging_composition() is True
        # A uniform scale has one degree of freedom, so at most one edge guide.
        snapped_edges = preview.canvas_snap_edges()
        assert len(snapped_edges) == 1
        assert len(preview.canvas_snap_guide_lines()) == 1
        assert session.observe().state == baseline.state
        preview.release_canvas_pointer(*target)
        workspace.wait_for(
            lambda: _transform(session) != before,
            description="the snapped scale drag to commit",
            observe=lambda: _transform(session),
        )
        after = session.observe()
        assert after.state.project_revision == (
            baseline.state.project_revision + 1
        )
        assert after.editing.history.entry_count == 1
        committed = _transform(session)
        # Only the single scale degree of freedom moved: no translation, no
        # stretch, rotation and mirror untouched.
        assert committed.position_x == before.position_x
        assert committed.position_y == before.position_y
        assert committed.rotation_degrees_cw == before.rotation_degrees_cw
        assert committed.mirror_horizontal is before.mirror_horizontal
        assert committed.scale != before.scale
        # The boundary the gesture really aligned sits on its canvas edge.
        workspace.process_events()
        snapped_points = preview.composition_frame_points()
        box = preview.canvas_rect()
        boundary = {
            "left": (min(point[0] for point in snapped_points), box.left()),
            "right": (max(point[0] for point in snapped_points), box.right()),
            "top": (min(point[1] for point in snapped_points), box.top()),
            "bottom": (max(point[1] for point in snapped_points), box.bottom()),
        }[snapped_edges[0]]
        assert abs(boundary[0] - float(boundary[1])) <= 2.0
        timeline.click_undo()
        workspace.wait_for(
            lambda: _transform(session) == before,
            description="one Undo to restore the scale",
            observe=lambda: _transform(session),
        )
    finally:
        _close(window, qt_application)
