"""FXK-UC-003: canvas multi-selection and batch Transform on the real Workspace.

Owner: ``movix.ui.qt``. These tests drive the formal Workspace Program canvas
with real pointer and keyboard events through the semantic Drivers:

* a click, a Shift toggle and a blank sweep change exactly the one accepted
  ``SelectionSummary`` the Timeline and Inspector already follow, with zero
  history entries;
* the shared visible boundary moves, scales and rotates every selected video
  Clip in one atomic transaction;
* a locked Track, a member that this frame does not draw and an animated member
  with no keyframe on this frame refuse the whole group with no side effects;
* an animated member with a keyframe on this frame updates that point instead of
  creating one;
* Escape discards the whole gesture, and the accepted values survive
  Save/Reopen.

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
    AnimatableParameter,
    ClipAnimation,
    ClipCompositing,
    ClipTransform,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ParameterTrack,
    PositionKeyframe,
    PositionValue,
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
from movix.core._clip import Clip, VideoElement  # noqa: E402
from movix.core._project_codec import project_to_bytes  # noqa: E402
from tests.preflight.expected_media_support import (  # noqa: E402
    expected_media_baseline,
)

_EDIT_RATE = FrameRate(25)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _near(
    actual: Fraction,
    expected: Fraction,
    tolerance: Fraction = Fraction(1, 100),
) -> bool:
    """Compare a pointer-driven value with the tolerance one pixel implies."""

    return abs(actual - expected) <= tolerance


def _scaled(x: Fraction, scale: Fraction) -> ClipCompositing:
    return ClipCompositing(
        transform=ClipTransform(
            position_x=x,
            position_y=Fraction(0),
            scale=scale,
            rotation_degrees_cw=Fraction(0),
        )
    )


def _half_scale(x: Fraction) -> ClipCompositing:
    return _scaled(x, Fraction(1, 2))


def _project(
    path: Path,
    *,
    first: ClipCompositing | None = None,
    second: ClipCompositing | None = None,
    lock_second: bool = False,
    second_range: TimeRange | None = None,
) -> Path:
    project = Project.create(
        name="Canvas multi-selection",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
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
    editor.add_track(track_id="track-v2", name="V2", kind=TrackKind.MEDIA)
    for clip_id, track_id, compositing, timeline_range in (
        (
            "clip-v1",
            "track-v1",
            first if first is not None else _half_scale(Fraction(-480)),
            TimeRange(Time.zero(), Time.seconds(1)),
        ),
        (
            "clip-v2",
            "track-v2",
            second if second is not None else _half_scale(Fraction(480)),
            second_range or TimeRange(Time.zero(), Time.seconds(1)),
        ),
    ):
        element = VideoElement(
            f"{clip_id}-element",
            "asset-1",
            "video-0",
            TimeRange(Time.zero(), Time.seconds(1)),
            TimeRange(Time.zero(), Time.seconds(1)),
        )
        editor.insert_clip(
            track_id,
            Clip(
                id=clip_id,
                name=clip_id,
                timeline_range=timeline_range,
                elements=(element,),
                primary_element_id=element.id,
                compositing=compositing,
            ),
        )
    if lock_second:
        editor.set_track_locked("track-v2", True)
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


def _compositing(session: object, clip_id: str) -> ClipCompositing:
    clip = session.observe().project.timeline.get_clip(clip_id)
    assert clip.compositing is not None
    return clip.compositing


def _open(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 2,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    preview = workspace.preview()
    workspace.wait_for(
        lambda: preview.canvas_selection_projection() is not None
        and len(preview.canvas_selection_projection().objects) >= 2,
        description="canvas object projection to appear",
        observe=lambda: len(
            preview.canvas_selection_projection().objects
        ),
    )
    return window, workspace, timeline, _current_session(window), preview


def _select_both(workspace: object, preview: object, timeline: object) -> None:
    preview.click_canvas_object("clip-v1")
    workspace.wait_for(
        lambda: timeline.selected_clip_ids() == ("clip-v1",),
        description="canvas click to select the lower object",
        observe=timeline.selected_clip_ids,
    )
    preview.click_canvas_object("clip-v2", shift=True)
    workspace.wait_for(
        lambda: set(timeline.selected_clip_ids()) == {"clip-v1", "clip-v2"},
        description="Shift click to add the upper object",
        observe=timeline.selected_clip_ids,
    )


def _close(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_canvas_click_shift_and_blank_click_only_change_selection(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_selection.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        baseline = session.observe()
        rect = preview.canvas_rect()

        # Clicking the lower object selects exactly it.
        preview.click_canvas_object("clip-v1")
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == ("clip-v1",),
            description="one click to select one object",
            observe=timeline.selected_clip_ids,
        )
        # Shift adds the overlapping-ish upper object, and Shift again removes.
        preview.click_canvas_object("clip-v2", shift=True)
        workspace.wait_for(
            lambda: len(timeline.selected_clip_ids()) == 2,
            description="Shift click to extend the selection",
            observe=timeline.selected_clip_ids,
        )
        preview.click_canvas_object("clip-v1", shift=True)
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == ("clip-v2",),
            description="Shift click to remove one member",
            observe=timeline.selected_clip_ids,
        )
        # A click on empty canvas clears the selection.
        preview.click_canvas_point(rect.left() + 5, rect.top() + 5)
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == (),
            description="blank click to clear the selection",
            observe=timeline.selected_clip_ids,
        )

        after = session.observe()
        assert after.state == baseline.state
        assert after.editing == baseline.editing
        assert after.state.project_revision == baseline.state.project_revision
    finally:
        _close(window, qt_application)


def test_canvas_marquee_selects_intersecting_objects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_marquee.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        baseline = session.observe()
        rect = preview.canvas_rect()
        lower = preview.canvas_object_points("clip-v1")
        upper = preview.canvas_object_points("clip-v2")

        # Sweep from empty canvas across the whole picture: both objects match.
        preview.drag_canvas_marquee(
            (rect.left() + 3, rect.top() + 3),
            (rect.right() - 3, rect.bottom() - 3),
        )
        workspace.wait_for(
            lambda: set(timeline.selected_clip_ids())
            == {"clip-v1", "clip-v2"},
            description="a full sweep to select both objects",
            observe=timeline.selected_clip_ids,
        )
        # A sweep from empty canvas over the lower object only replaces the
        # selection with it.
        lower_center = (
            sum(point[0] for point in lower) / len(lower),
            sum(point[1] for point in lower) / len(lower),
        )
        preview.drag_canvas_marquee(
            (rect.left() + 3, rect.top() + 3),
            lower_center,
        )
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == ("clip-v1",),
            description="a partial sweep to select one object",
            observe=timeline.selected_clip_ids,
        )
        # Shift keeps the existing member and adds the swept one.
        upper_center = (
            sum(point[0] for point in upper) / len(upper),
            sum(point[1] for point in upper) / len(upper),
        )
        preview.drag_canvas_marquee(
            (rect.right() - 3, rect.top() + 3),
            upper_center,
            shift=True,
        )
        workspace.wait_for(
            lambda: set(timeline.selected_clip_ids())
            == {"clip-v1", "clip-v2"},
            description="a Shift sweep to extend the selection",
            observe=timeline.selected_clip_ids,
        )

        after = session.observe()
        assert after.state == baseline.state
        assert after.editing == baseline.editing
    finally:
        _close(window, qt_application)


def test_group_translate_is_one_transaction_with_one_undo(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_group_move.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        _select_both(workspace, preview, timeline)
        baseline = session.observe()
        first_before = _compositing(session, "clip-v1").transform
        second_before = _compositing(session, "clip-v2").transform
        frame = preview.canvas_selection_frame_points()
        assert frame
        center = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )

        # 1. The drag itself only publishes the session-only monitor draft.
        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + 60, center[1] + 30)
        assert preview.is_dragging_canvas_selection() is True
        assert preview.canvas_selection_draft() is not None
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing
        preview.release_canvas_pointer(center[0] + 60, center[1] + 30)

        workspace.wait_for(
            lambda: _compositing(session, "clip-v2").transform.position_x
            != second_before.position_x,
            description="the group drag to commit",
            observe=lambda: _compositing(
                session, "clip-v2"
            ).transform.position_x,
        )
        after = session.observe()
        assert after.state.project_revision == (
            baseline.state.project_revision + 1
        )
        assert after.editing.history.entry_count == 1
        first_after = _compositing(session, "clip-v1").transform
        second_after = _compositing(session, "clip-v2").transform
        first_dx = first_after.position_x - first_before.position_x
        second_dx = second_after.position_x - second_before.position_x
        assert first_dx == second_dx != Fraction(0)
        assert (
            first_after.position_y - first_before.position_y
            == second_after.position_y - second_before.position_y
            != Fraction(0)
        )
        # Scale, rotation and everything else stay untouched.
        assert first_after.scale == first_before.scale
        assert second_after.rotation_degrees_cw == (
            second_before.rotation_degrees_cw
        )

        # 2. One Undo restores the whole group.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _compositing(session, "clip-v1").transform
            == first_before,
            description="one Undo to restore the whole group",
            observe=lambda: _compositing(session, "clip-v1").transform,
        )
        assert _compositing(session, "clip-v2").transform == second_before
    finally:
        _close(window, qt_application)


def test_group_scale_and_rotation_use_the_shared_boundary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_group_scale.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        _select_both(workspace, preview, timeline)
        before = _compositing(session, "clip-v1")

        preview.drag_canvas_handle("bottom_right", factor=2.0)
        workspace.wait_for(
            lambda: _compositing(session, "clip-v1").transform.scale
            != before.transform.scale,
            description="the shared-boundary scale to commit",
            observe=lambda: _compositing(
                session, "clip-v1"
            ).transform.scale,
        )
        scaled = _compositing(session, "clip-v1")
        assert _near(scaled.transform.scale, Fraction(1))
        assert _near(
            _compositing(session, "clip-v2").transform.scale, Fraction(1)
        )
        assert session.observe().editing.history.entry_count == 1

        # The rotation handle turns both members by the same clockwise angle.
        preview.drag_canvas_handle(
            "rotate", angle_degrees=90.0
        )
        workspace.wait_for(
            lambda: _compositing(session, "clip-v1")
            .transform.rotation_degrees_cw
            != Fraction(0),
            description="the shared-boundary rotation to commit",
            observe=lambda: _compositing(
                session, "clip-v1"
            ).transform.rotation_degrees_cw,
        )
        rotated = _compositing(session, "clip-v1").transform
        second = _compositing(session, "clip-v2").transform
        assert rotated.rotation_degrees_cw == second.rotation_degrees_cw
        assert _near(
            rotated.rotation_degrees_cw,
            Fraction(90),
            tolerance=Fraction(1, 2),
        )
        assert session.observe().editing.history.entry_count == 2
    finally:
        _close(window, qt_application)


def test_escape_discards_the_whole_group_gesture(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_group_escape.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        _select_both(workspace, preview, timeline)
        baseline = session.observe()
        frame = preview.canvas_selection_frame_points()
        center = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )

        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + 40, center[1] + 40)
        assert preview.canvas_selection_draft() is not None
        preview.escape_canvas_gesture()

        assert preview.is_dragging_canvas_selection() is False
        assert preview.canvas_selection_draft() is None
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing
    finally:
        _close(window, qt_application)


def test_locked_track_refuses_the_whole_group(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_group_locked.movix", lock_second=True)
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        _select_both(workspace, preview, timeline)
        baseline = session.observe()
        frame = preview.canvas_selection_frame_points()
        center = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )

        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + 60, center[1] + 0)
        preview.release_canvas_pointer(center[0] + 60, center[1] + 0)

        assert "locked" in window.statusBar().currentMessage().lower()
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing
    finally:
        _close(window, qt_application)


def test_animated_member_without_a_keyframe_refuses_the_whole_group(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    animated = ClipCompositing(
        transform=ClipTransform(
            position_x=Fraction(480),
            position_y=Fraction(0),
            scale=Fraction(1, 2),
            rotation_degrees_cw=Fraction(0),
        ),
        animation=ClipAnimation(
            position=ParameterTrack(
                AnimatableParameter.POSITION,
                (
                    PositionKeyframe(
                        "kf-late",
                        Time.frames(20, _EDIT_RATE),
                        PositionValue(Fraction(100), Fraction(0)),
                    ),
                ),
            )
        ),
    )
    path = _project(tmp_path / "canvas_group_animated.movix", second=animated)
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        _select_both(workspace, preview, timeline)
        baseline = session.observe()
        frame = preview.canvas_selection_frame_points()
        center = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )

        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + 50, center[1] + 0)
        preview.release_canvas_pointer(center[0] + 50, center[1] + 0)

        assert "no keyframe" in window.statusBar().currentMessage().lower()
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing
    finally:
        _close(window, qt_application)


def test_animated_member_with_a_point_updates_that_point(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    animated = ClipCompositing(
        transform=ClipTransform(
            position_x=Fraction(480),
            position_y=Fraction(0),
            scale=Fraction(1, 2),
            rotation_degrees_cw=Fraction(0),
        ),
        animation=ClipAnimation(
            position=ParameterTrack(
                AnimatableParameter.POSITION,
                (
                    PositionKeyframe(
                        "kf-now",
                        Time.zero(),
                        PositionValue(Fraction(580), Fraction(0)),
                    ),
                ),
            )
        ),
    )
    path = _project(
        tmp_path / "canvas_group_animated_point.movix", second=animated
    )
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        _select_both(workspace, preview, timeline)
        baseline = session.observe()
        frame = preview.canvas_selection_frame_points()
        center = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )

        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + 48, center[1] + 0)
        preview.release_canvas_pointer(center[0] + 48, center[1] + 0)

        workspace.wait_for(
            lambda: _compositing(session, "clip-v2").animation is not None
            and _compositing(
                session, "clip-v2"
            ).animation.position.keyframes[0].value
            != PositionValue(Fraction(580), Fraction(0)),
            description="the group gesture to update the existing keyframe",
            observe=lambda: _compositing(
                session, "clip-v2"
            ).animation.position.keyframes[0].value,
        )
        after = session.observe()
        assert after.state.project_revision == (
            baseline.state.project_revision + 1
        )
        assert after.editing.history.entry_count == 1
        compositing = _compositing(session, "clip-v2")
        # The static value stays untouched: the update went to the point.
        assert compositing.transform.position_x == Fraction(480)
        assert compositing.animation is not None
        assert (
            compositing.animation.position.keyframes[0].id == "kf-now"
        )
        assert session.observe().project.timeline.get_clip(
            "clip-v2"
        ).compositing.animation.position.keyframes[0].time == Time.zero()

        timeline.click_undo()
        workspace.wait_for(
            lambda: _compositing(
                session, "clip-v2"
            ).animation.position.keyframes[0].value
            == PositionValue(Fraction(580), Fraction(0)),
            description="one Undo to restore the keyframe value",
        )
    finally:
        _close(window, qt_application)


def test_group_transform_survives_save_and_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "canvas_group_save.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        _select_both(workspace, preview, timeline)
        frame = preview.canvas_selection_frame_points()
        center = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )
        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + 60, center[1] + 30)
        preview.release_canvas_pointer(center[0] + 60, center[1] + 30)
        workspace.wait_for(
            lambda: _compositing(session, "clip-v2").transform.position_x
            != Fraction(480),
            description="the group drag to commit before saving",
            observe=lambda: _compositing(
                session, "clip-v2"
            ).transform.position_x,
        )
        saved_first = _compositing(session, "clip-v1").transform
        saved_second = _compositing(session, "clip-v2").transform
        workspace.save_current_project()
        workspace.wait_for(
            lambda: not session.observe().state.is_dirty,
            description="Ctrl+S to save the group transform",
        )

        reopened = WorkspaceWindow()
        try:
            assert reopened.open_project(path) is not None
            reopened.resize(1_920, 1_080)
            reopened.show()
            qt_application.processEvents()
            project = _current_session(reopened).observe().project
            for clip_id, expected in (
                ("clip-v1", saved_first),
                ("clip-v2", saved_second),
            ):
                compositing = project.timeline.get_clip(clip_id).compositing
                assert compositing is not None
                assert compositing.transform == expected
        finally:
            reopened.close()
    finally:
        _close(window, qt_application)


def test_tab_switch_cancels_the_group_gesture_and_keeps_tabs_isolated(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    first_path = _project(tmp_path / "tab_first.movix")
    second_path = _project(tmp_path / "tab_second.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, first_session, preview = _open(
            window, qt_application, first_path
        )
        _select_both(workspace, preview, timeline)
        baseline = first_session.observe()
        frame = preview.canvas_selection_frame_points()
        center = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )
        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + 50, center[1] + 20)
        assert preview.is_dragging_canvas_selection() is True
        assert preview.canvas_selection_draft() is not None

        # Opening another Project switches tabs: the gesture and its draft die
        # with the tab that owned them.
        assert window.open_project(second_path) is not None
        workspace.process_events()
        assert preview.is_dragging_canvas_selection() is False
        assert preview.canvas_selection_draft() is None

        workspace.select_tab(0)
        workspace.process_events()
        preview.release_canvas_pointer(center[0] + 50, center[1] + 20)
        assert first_session.observe().state == baseline.state
        assert first_session.observe().editing == baseline.editing
        assert first_session.observe().state.project_revision == (
            baseline.state.project_revision
        )
    finally:
        _close(window, qt_application)


# --- Press arbitration: selection vs transform gesture (Contract §9.5) ------


def _session_state(session: object) -> tuple[object, object]:
    observed = session.observe()
    return observed.state, observed.editing


def _lower_only_point(preview: object) -> tuple[float, float]:
    """Return a point the lower object owns but the top one does not."""

    lower = preview.canvas_object_points("clip-v1")
    upper = preview.canvas_object_points("clip-v2")
    lower_left = min(point[0] for point in lower)
    upper_left = min(point[0] for point in upper)
    assert lower_left + 20 < upper_left
    return (
        lower_left + 20,
        sum(point[1] for point in lower) / len(lower),
    )


def test_shift_click_on_the_only_selected_object_clears_the_selection(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "arbitration_shift_self.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        baseline = _session_state(session)
        preview.click_canvas_object("clip-v1")
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == ("clip-v1",),
            description="one click to select the object",
            observe=timeline.selected_clip_ids,
        )
        assert preview.composition_frame_visible() is True
        assert "video" in workspace.inspector_visible_categories()

        # Shift clicking the only selected object removes it: the composition
        # frame body is a transform surface, not an unconditional drag.
        preview.click_canvas_object("clip-v1", shift=True)
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == (),
            description="Shift click to clear the selection",
            observe=timeline.selected_clip_ids,
        )
        assert preview.composition_frame_visible() is False
        assert "video" not in workspace.inspector_visible_categories()
        assert workspace.inspector_context_text()

        # Shift clicking it again selects it back.
        preview.click_canvas_object("clip-v1", shift=True)
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == ("clip-v1",),
            description="Shift click to select the object again",
            observe=timeline.selected_clip_ids,
        )
        assert "video" in workspace.inspector_visible_categories()
        assert _session_state(session) == baseline
    finally:
        _close(window, qt_application)


def test_selected_lower_object_does_not_steal_the_top_object_click(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(
        tmp_path / "arbitration_overlap.movix",
        first=_half_scale(Fraction(-200)),
        second=_half_scale(Fraction(200)),
    )
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        baseline = _session_state(session)
        lower_point = _lower_only_point(preview)

        preview.click_canvas_point(*lower_point)
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == ("clip-v1",),
            description="one click to select the lower object",
            observe=timeline.selected_clip_ids,
        )
        # The selected lower object's frame covers the upper object's area, but
        # a plain click always follows the topmost object.
        preview.click_canvas_object("clip-v2")
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == ("clip-v2",),
            description="the topmost object to win the plain click",
            observe=timeline.selected_clip_ids,
        )
        # Shift adds the lower object where only it is visible, then removes the
        # top object where it is the topmost hit again.
        preview.click_canvas_point(*lower_point, shift=True)
        workspace.wait_for(
            lambda: set(timeline.selected_clip_ids())
            == {"clip-v1", "clip-v2"},
            description="Shift click to add the lower object",
            observe=timeline.selected_clip_ids,
        )
        assert "video" not in workspace.inspector_visible_categories()
        assert workspace.inspector_context_text()
        preview.click_canvas_object("clip-v2", shift=True)
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == ("clip-v1",),
            description="Shift click to remove the topmost object",
            observe=timeline.selected_clip_ids,
        )
        assert "video" in workspace.inspector_visible_categories()
        assert _session_state(session) == baseline
    finally:
        _close(window, qt_application)


def test_blank_click_inside_the_shared_boundary_clears_or_keeps(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(
        tmp_path / "arbitration_blank_gap.movix",
        first=_scaled(Fraction(-480), Fraction(1, 4)),
        second=_scaled(Fraction(480), Fraction(1, 4)),
    )
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        baseline = _session_state(session)
        _select_both(workspace, preview, timeline)
        frame = preview.canvas_selection_frame_points()
        center = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )

        # A click that hits no member but sits inside the shared boundary is a
        # blank click: it clears the selection without a transaction.
        preview.click_canvas_point(*center)
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == (),
            description="a blank click inside the boundary to clear",
            observe=timeline.selected_clip_ids,
        )
        assert "video" not in workspace.inspector_visible_categories()

        # The same blank click with Shift keeps the existing selection.
        _select_both(workspace, preview, timeline)
        preview.click_canvas_point(*center, shift=True)
        for _ in range(5):
            workspace.process_events()
        assert set(timeline.selected_clip_ids()) == {"clip-v1", "clip-v2"}
        assert _session_state(session) == baseline
    finally:
        _close(window, qt_application)


def test_single_object_body_click_and_drag_are_distinguished(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "arbitration_single_body.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        preview.click_canvas_object("clip-v1")
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == ("clip-v1",),
            description="one click to select the object",
            observe=timeline.selected_clip_ids,
        )
        baseline = _session_state(session)
        frame = preview.composition_frame_points()
        center_point = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )

        # A click on the frame body keeps the selection and writes nothing.
        preview.click_canvas_point(*center_point)
        workspace.process_events()
        assert timeline.selected_clip_ids() == ("clip-v1",)
        assert _session_state(session) == baseline
        assert preview.is_dragging_composition() is False

        # Movement past the threshold starts the same body drag as before, and
        # Escape still discards it with zero side effects.
        preview.press_canvas_point(*center_point)
        preview.move_canvas_pointer(
            center_point[0] + 60, center_point[1] + 30
        )
        assert preview.is_dragging_composition() is True
        preview.escape_canvas_gesture()
        assert preview.is_dragging_composition() is False
        assert _session_state(session) == baseline

        # One real drag commits exactly one transaction.
        preview.press_canvas_point(*center_point)
        preview.move_canvas_pointer(
            center_point[0] + 60, center_point[1] + 30
        )
        preview.release_canvas_pointer(
            center_point[0] + 60, center_point[1] + 30
        )
        workspace.wait_for(
            lambda: _compositing(session, "clip-v1").transform.position_x
            > Fraction(-480),
            description="the single body drag to commit",
            observe=lambda: _compositing(
                session, "clip-v1"
            ).transform.position_x,
        )
        assert session.observe().editing.history.entry_count == 1
        assert timeline.selected_clip_ids() == ("clip-v1",)
    finally:
        _close(window, qt_application)


def test_shared_boundary_click_below_threshold_does_not_transform(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(
        tmp_path / "arbitration_threshold.movix",
        first=_scaled(Fraction(-480), Fraction(1, 4)),
        second=_scaled(Fraction(480), Fraction(1, 4)),
    )
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        _select_both(workspace, preview, timeline)
        baseline = _session_state(session)
        frame = preview.canvas_selection_frame_points()
        center = (
            sum(point[0] for point in frame) / len(frame),
            sum(point[1] for point in frame) / len(frame),
        )

        # Two pixels is below the drag threshold: the press resolves as one
        # blank click (clearing the selection) and never becomes a gesture.
        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + 2, center[1] + 1)
        assert preview.is_dragging_canvas_selection() is False
        preview.release_canvas_pointer(center[0] + 2, center[1] + 1)
        assert preview.canvas_selection_draft() is None
        assert _session_state(session) == baseline
        assert session.observe().editing.history.entry_count == 0

        # The same press with real movement keeps the batch translate path.
        _select_both(workspace, preview, timeline)
        preview.press_canvas_point(*center)
        preview.move_canvas_pointer(center[0] + 60, center[1] + 30)
        assert preview.is_dragging_canvas_selection() is True
        preview.release_canvas_pointer(center[0] + 60, center[1] + 30)
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the batch drag to commit one transaction",
            observe=lambda: session.observe().editing.history.entry_count,
        )
        assert timeline.selected_clip_ids() == ("clip-v1", "clip-v2")
    finally:
        _close(window, qt_application)


def test_composition_corner_and_crop_handles_keep_their_gestures(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.core import ClipEffectKind, CropEffectParams
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "arbitration_handles.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _open(
            window, qt_application, path
        )
        preview.click_canvas_object("clip-v1")
        workspace.wait_for(
            lambda: timeline.selected_clip_ids() == ("clip-v1",),
            description="one click to select the object",
            observe=timeline.selected_clip_ids,
        )

        # The explicit composition corner handle still scales immediately.
        preview.drag_composition_corner(2, 1.5)
        workspace.wait_for(
            lambda: _compositing(session, "clip-v1").transform.scale
            > Fraction(1, 2),
            description="the composition corner to scale",
            observe=lambda: _compositing(
                session, "clip-v1"
            ).transform.scale,
        )
        assert timeline.selected_clip_ids() == ("clip-v1",)
        assert session.observe().editing.history.entry_count == 1

        # The explicit Crop handle still owns its own gesture and commits once.
        workspace.open_inspector_page("effects")
        preview.click_effect_add("crop")
        workspace.wait_for(
            lambda: preview.crop_mode_active()
            and preview.crop_drag_enabled(),
            description="the new Crop entry to enter canvas crop mode",
            observe=preview.crop_mode_active,
        )
        start_x, start_y = preview.crop_handle_point("left")
        entries_before_crop_drag = (
            session.observe().editing.history.entry_count
        )
        preview.press_crop_handle("left")
        preview.move_crop_handle_to(start_x + 40.0, start_y)
        preview.release_crop_handle(start_x + 40.0, start_y)
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count
            == entries_before_crop_drag + 1,
            description="the Crop handle drag to commit one transaction",
            observe=lambda: session.observe().editing.history.entry_count,
        )
        clip = session.observe().project.timeline.get_clip("clip-v1")
        crop = clip.effects[0]
        assert crop.kind is ClipEffectKind.CROP
        assert isinstance(crop.params, CropEffectParams)
        assert crop.params.left > Fraction(0)
        assert timeline.selected_clip_ids() == ("clip-v1",)
    finally:
        _close(window, qt_application)
