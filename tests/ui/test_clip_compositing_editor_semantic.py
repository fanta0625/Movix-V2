"""Semantic UI tests for the Program Monitor Transform / Opacity editor.

These drive the real Qt control path required by the Effects / Compositing
Contract §9: the Program Monitor composition frame (body drag / corner scale),
the numeric settings fields and the session-only monitor zoom, all resolved
through the real ``WorkspaceCommandInvocation`` -> ``SetClipTransformEdit`` /
``SetClipOpacityEdit`` command -> single history engine path.

They assert the observable results of Contract §10: one revision per valid
release, release-only commit, cancel/stale zero side effects, no-op unchanged,
Undo/Redo, locked rejection and monitor zoom never writing the Project.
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
from movix.core._clip import Clip, ClipCompositing, VideoElement  # noqa: E402
from movix.core._project_codec import project_to_bytes  # noqa: E402
from tests.preflight.expected_media_support import (  # noqa: E402
    expected_media_baseline,
)

_EDIT_RATE = FrameRate(25)
_TRANSFORM_X = "movix-preview-transform-x"
_TRANSFORM_Y = "movix-preview-transform-y"
_TRANSFORM_SCALE = "movix-preview-transform-scale"
_TRANSFORM_ROTATION = "movix-preview-transform-rotation"
_OPACITY = "movix-preview-opacity"


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _project(path: Path, *, locked: bool = False) -> Path:
    project = Project.create(
        name="Compositing Editor",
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
    if locked:
        editor.set_track_locked("track-v1", True)
    element = VideoElement(
        "clip-v1-element",
        "asset-1",
        "video-0",
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.zero(), Time.seconds(1)),
    )
    editor.insert_clip(
        "track-v1",
        Clip(
            id="clip-v1",
            name="clip-v1",
            timeline_range=TimeRange(Time.seconds(1), Time.seconds(1)),
            elements=(element,),
            primary_element_id=element.id,
            compositing=ClipCompositing(),
        ),
    )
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


def _compositing(session: object) -> ClipCompositing:
    clip = session.observe().project.timeline.get_clip("clip-v1")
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
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    return workspace, timeline, _current_session(window)


def _select(window: object, application: object, path: Path):
    workspace, timeline, session = _open(window, application, path)
    preview = workspace.preview()
    timeline.select_clip("clip-v1")
    workspace.wait_for(
        lambda: preview.composition_frame_visible(),
        description="composition frame to appear for the selected clip",
        observe=preview.composition_frame_visible,
    )
    return window, workspace, timeline, session, preview


def test_composition_frame_drag_scales_and_commits_on_release(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "composition_drag.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        baseline = session.observe()
        assert baseline.editing.history.entry_count == 0
        projection = preview.composition_projection()
        assert projection is not None
        assert projection.transform.scale == Fraction(1)

        # 1. Body drag only updates the UI draft until release.
        preview.press_composition_center()
        preview.move_composition_by(60, 30)
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing
        assert preview.is_dragging_composition() is True
        preview.release_composition(60, 30)
        workspace.wait_for(
            lambda: _compositing(session).transform.position_x > 0,
            description="body drag to commit a positive position_x",
            observe=lambda: _compositing(session).transform.position_x,
        )
        after_move = session.observe()
        assert after_move.state.project_revision == (
            baseline.state.project_revision + 1
        )
        assert after_move.editing.history.entry_count == 1
        assert _compositing(session).transform.position_y > 0

        # 2. Corner drag scales around the source center and commits once.
        revision_before_scale = after_move.state.project_revision
        preview.drag_composition_corner(2, 2.0)
        workspace.wait_for(
            lambda: _compositing(session).transform.scale > Fraction(3, 2),
            description="corner drag to commit an enlarged scale",
            observe=lambda: _compositing(session).transform.scale,
        )
        after_scale = session.observe()
        assert after_scale.state.project_revision == revision_before_scale + 1
        assert after_scale.editing.history.entry_count == 2

        # 3. Escape discards an in-flight draft with zero side effects.
        frozen = session.observe()
        preview.press_composition_center()
        preview.move_composition_by(-40, -20)
        preview.escape_composition_drag()
        assert preview.is_dragging_composition() is False
        assert session.observe().state == frozen.state
        assert session.observe().editing == frozen.editing

        # 4. Undo/Redo restore the exact values.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _compositing(session).transform.scale == Fraction(1),
            description="undo to restore the pre-scale transform",
            observe=lambda: _compositing(session).transform.scale,
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _compositing(session).transform.scale > Fraction(3, 2),
            description="redo to restore the scaled transform",
            observe=lambda: _compositing(session).transform.scale,
        )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_settings_fields_commit_same_persistent_values(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "composition_fields.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )

        preview.set_compositing_field(_TRANSFORM_X, "100")
        workspace.wait_for(
            lambda: _compositing(session).transform.position_x == Fraction(100),
            description="settings X field to commit",
            observe=lambda: _compositing(session).transform.position_x,
        )
        after_x = session.observe()
        assert after_x.editing.history.entry_count == 1

        preview.set_compositing_field(_TRANSFORM_SCALE, "3/2")
        workspace.wait_for(
            lambda: _compositing(session).transform.scale == Fraction(3, 2),
            description="settings Scale field to commit",
            observe=lambda: _compositing(session).transform.scale,
        )
        after_scale = session.observe()
        assert after_scale.state.project_revision == (
            after_x.state.project_revision + 1
        )
        assert after_scale.editing.history.entry_count == 2

        preview.set_compositing_field(_TRANSFORM_ROTATION, "-90")
        workspace.wait_for(
            lambda: _compositing(session).transform.rotation_degrees_cw
            == Fraction(270),
            description="negative rotation to normalize through the real field",
        )
        assert preview.compositing_field_text(_TRANSFORM_ROTATION) == "270"

        # A no-op submission must not create an entry or advance the revision.
        frozen = session.observe()
        preview.set_compositing_field(_TRANSFORM_SCALE, "3/2")
        assert session.observe().editing == frozen.editing
        assert session.observe().state == frozen.state

        preview.set_compositing_field(_OPACITY, "0.5")
        workspace.wait_for(
            lambda: _compositing(session).opacity == Fraction(1, 2),
            description="opacity field to commit",
            observe=lambda: _compositing(session).opacity,
        )
        after_opacity = session.observe()
        assert after_opacity.state.project_revision == (
            frozen.state.project_revision + 1
        )
        compositing = _compositing(session)
        assert compositing.transform.position_x == Fraction(100)
        assert compositing.transform.scale == Fraction(3, 2)
        assert compositing.transform.rotation_degrees_cw == Fraction(270)

        # An out-of-range opacity reverts to the current Project value.
        preview.set_compositing_field(_OPACITY, "3/2")
        assert _compositing(session).opacity == Fraction(1, 2)
        assert session.observe().editing == after_opacity.editing
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_locked_target_and_monitor_zoom_zero_project_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "composition_locked.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        baseline = session.observe()

        # Monitor zoom is session-only: it never writes the Project.
        preview.set_monitor_zoom(2.0)
        assert preview.monitor_zoom() == pytest.approx(2.0)
        assert session.observe().state == baseline.state
        assert session.observe().editing == baseline.editing

        # Locking the owning Track rejects the submission with zero side effects.
        timeline.toggle_track_lock(0)
        workspace.wait_for(
            lambda: session.observe().project.timeline.get_track("track-v1").locked
            is True,
            description="track V1 to become locked",
            observe=lambda: session.observe().project.timeline.get_track(
                "track-v1"
            ).locked,
        )
        locked_state = session.observe()
        # A locked Track disables the editor controls; the draft cannot be sent.
        assert not preview.compositing_field_enabled(_TRANSFORM_X)
        assert not preview.compositing_field_enabled(_OPACITY)
        assert not preview.blend_mode_enabled()
        workspace.process_events()
        assert _compositing(session).transform.position_x == Fraction(0)
        assert session.observe().editing == locked_state.editing
        assert session.observe().state == locked_state.state
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_save_reopen_restores_compositing(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "composition_save.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        preview.set_compositing_field(_TRANSFORM_X, "120")
        workspace.wait_for(
            lambda: _compositing(session).transform.position_x == Fraction(120),
            description="X to commit before save",
            observe=lambda: _compositing(session).transform.position_x,
        )
        preview.set_compositing_field(_OPACITY, "0.25")
        workspace.wait_for(
            lambda: _compositing(session).opacity == Fraction(1, 4),
            description="opacity to commit before save",
            observe=lambda: _compositing(session).opacity,
        )
        preview.set_compositing_field(_TRANSFORM_ROTATION, "45/2")
        preview.set_compositing_field(_TRANSFORM_SCALE, "3/2")
        workspace.save_current_project()
        workspace.wait_for(
            lambda: not session.observe().state.is_dirty,
            description="Ctrl+S to save the current compositing values",
        )

        reopened = WorkspaceWindow()
        try:
            assert reopened.open_project(path) is not None
            reopened.resize(1_920, 1_080)
            reopened.show()
            qt_application.processEvents()
            project = _current_session(reopened).observe().project
            compositing = project.timeline.get_clip("clip-v1").compositing
            assert compositing is not None
            assert compositing.transform.position_x == Fraction(120)
            assert compositing.transform.scale == Fraction(3, 2)
            assert compositing.transform.rotation_degrees_cw == Fraction(45, 2)
            assert compositing.opacity == Fraction(1, 4)
        finally:
            reopened.close()
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_tab_switch_cancels_drag_and_keeps_compositing_isolated(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    first_path = _project(tmp_path / "first.movix")
    second_path = _project(tmp_path / "second.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, first, preview = _select(
            window, qt_application, first_path
        )
        preview.set_compositing_field(_TRANSFORM_X, "25")
        baseline = first.observe()
        preview.press_composition_center()
        preview.move_composition_by(40, 20)
        assert preview.is_dragging_composition()

        assert window.open_project(second_path) is not None
        workspace.process_events()
        second = _current_session(window)
        assert not preview.is_dragging_composition()
        second_timeline = workspace.timeline()
        second_timeline.select_clip("clip-v1")
        second_preview = workspace.preview()
        second_preview.set_compositing_field(_OPACITY, "1/3")
        assert _compositing(second).opacity == Fraction(1, 3)
        assert _compositing(second).transform.position_x == Fraction(0)

        workspace.select_tab(0)
        preview.release_composition()
        assert first.observe().state == baseline.state
        assert first.observe().editing == baseline.editing
        assert _compositing(first).opacity == Fraction(1)
        assert _compositing(first).transform.position_x == Fraction(25)
        assert _compositing(second).opacity == Fraction(1, 3)
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


@pytest.mark.parametrize("opacity", [False, True])
def test_static_reset_is_one_undoable_edit_and_preserves_other_family(
    qt_application: object,
    tmp_path: Path,
    opacity: bool,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "reset.movix")
    window = WorkspaceWindow()
    try:
        _, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        for field, value in (
            (_TRANSFORM_X, "120"), (_TRANSFORM_Y, "-35"),
            (_TRANSFORM_SCALE, "3/2"), (_TRANSFORM_ROTATION, "45"),
            (_OPACITY, "1/4"),
        ):
            preview.set_compositing_field(field, value)
        original = _compositing(session)
        baseline = session.observe()
        preview.reset_compositing(opacity=opacity)
        reset = _compositing(session)
        assert reset.transform == (
            original.transform if opacity else ClipTransform()
        )
        assert reset.opacity == (Fraction(1) if opacity else original.opacity)
        after = session.observe()
        assert after.state.project_revision == baseline.state.project_revision + 1
        assert after.editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )

        # Already-default reset and discarded numeric drafts are no-ops.
        field = _OPACITY if opacity else _TRANSFORM_X
        preview.set_compositing_field(field, "0.5", commit=False)
        preview.reset_compositing(opacity=opacity)
        assert session.observe().state == after.state
        assert session.observe().editing == after.editing
        assert preview.compositing_field_text(field) == ("1" if opacity else "0")

        timeline.click_undo()
        assert _compositing(session) == original
        timeline.click_redo()
        assert _compositing(session) == reset
        timeline.toggle_track_lock(0)
        locked = session.observe()
        # The other family is still non-default and the locked Track disables
        # both reset and numeric controls, so no draft can be sent.
        assert not preview.compositing_field_enabled(
            _OPACITY if not opacity else _TRANSFORM_X
        )
        assert not preview.blend_mode_enabled()
        assert session.observe().state == locked.state
        assert session.observe().editing == locked.editing
        assert _compositing(session) == reset
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_revision_change_during_input_commit_discards_reset(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "stale_reset.movix")
    window = WorkspaceWindow()
    try:
        _, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        preview.set_compositing_field(_TRANSFORM_X, "120")
        preview.set_compositing_field(_TRANSFORM_Y, "35")
        before_reset = _compositing(session)
        input_method = qt_application.inputMethod()
        commit = input_method.commit
        intervened = False

        def commit_with_undo() -> None:
            nonlocal intervened
            commit()
            if not intervened:
                intervened = True
                timeline.click_undo()

        # Model a pending IME/event-loop completion using the existing Qt port;
        # both the intervening Undo and Reset still originate at real controls.
        monkeypatch.setattr(input_method, "commit", commit_with_undo)
        preview.reset_compositing()
        assert intervened
        assert _compositing(session).transform.position_x == Fraction(120)
        assert _compositing(session).transform.position_y == Fraction(0)
        assert session.observe().editing.history.entry_count == 2
        timeline.click_redo()
        assert _compositing(session) == before_reset
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
