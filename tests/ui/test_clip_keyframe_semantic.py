"""Semantic acceptance for the Transform / Opacity keyframe Inspector and lane.

Drives the real Workspace Program Monitor keyframe controls and the Timeline
keyframe lane through the semantic Driver. Every persistent change goes through
the real command bus and the single unified history engine; no test writes
Project state directly.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (  # noqa: E402
    AnimatableParameter,
    FrameRate,
    KeyframeInterpolation,
    PositionValue,
    Time,
)

from tests.ui.test_clip_compositing_editor_semantic import (  # noqa: E402
    _current_session,
    _project,
    _select,
)

_PARAMETER = AnimatableParameter
_EDIT_RATE = FrameRate(25)


def _at(frame: int) -> Time:
    return Time.frames(frame, _EDIT_RATE)


def _clip(session):
    return session.observe().project.timeline.get_clip("clip-v1")


def _compositing(session):
    return _clip(session).compositing


def test_keyframe_inspector_and_lane_acceptance(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "keyframes.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        baseline = session.observe()
        assert baseline.editing.history.entry_count == 0

        # 1. The Inspector shows the four legal parameters and starts static.
        preview.select_keyframe_parameter(_PARAMETER.OPACITY)
        projection = preview.keyframe_projection()
        assert projection is not None
        assert preview.keyframe_state_text().startswith("Static")
        assert preview.keyframe_value_text() == "1"
        assert preview.keyframe_control_enabled("movix-keyframe-reset") is False

        # 2. Seek to the second frame, then Add Keyframe records the value.
        preview.set_program_playhead(_at(30))
        preview.set_keyframe_value("1/2", commit=True)
        workspace.wait_for(
            lambda: _compositing(session).opacity == Fraction(1, 2),
            description="static opacity field to commit",
            observe=lambda: _compositing(session).opacity,
        )
        before_add = session.observe()
        preview.click_keyframe_control("movix-keyframe-add")
        workspace.wait_for(
            lambda: _compositing(session).animation is not None,
            description="Add Keyframe to commit one point",
            observe=lambda: _compositing(session).animation,
        )
        after_add = session.observe()
        assert after_add.editing.history.entry_count == (
            before_add.editing.history.entry_count + 1
        )
        assert (
            after_add.state.project_revision
            == before_add.state.project_revision + 1
        )
        assert (
            before_add.state.project_revision
            == baseline.state.project_revision + 1
        )
        track = _compositing(session).animation.opacity
        assert track is not None
        first_id = track.keyframes[0].id
        assert track.keyframes[0].value == Fraction(1, 2)
        assert preview.keyframe_state_text().startswith("On keyframe")

        # 3. Add a second point, then the lane shows both and selects one.
        preview.set_program_playhead(_at(40))
        preview.click_keyframe_control("movix-keyframe-add")
        workspace.wait_for(
            lambda: len(_compositing(session).animation.opacity.keyframes) == 2,
            description="second keyframe to commit",
            observe=lambda: len(
                _compositing(session).animation.opacity.keyframes
            ),
        )
        preview.set_program_playhead(_at(30))
        positions = preview.lane_positions()
        assert len(positions) == 2
        preview.click_lane_x(positions[0][1])
        assert preview.lane_selected_id() == first_id

        # 4. Interpolation applies to the outgoing segment of the hit point.
        preview.set_keyframe_interpolation(KeyframeInterpolation.EASE_IN_OUT)
        workspace.wait_for(
            lambda: (
                _compositing(session).animation.opacity.keyframes[0].interpolation
                is KeyframeInterpolation.EASE_IN_OUT
            ),
            description="interpolation to commit",
            observe=lambda: (
                _compositing(session).animation.opacity.keyframes[0].interpolation
            ),
        )
        assert preview.keyframe_interpolation() is KeyframeInterpolation.EASE_IN_OUT

        # 5. Previous/Next navigation stays on the current parameter.
        preview.select_keyframe_parameter(_PARAMETER.OPACITY)
        assert preview.keyframe_control_enabled("movix-keyframe-previous") is False
        preview.click_keyframe_control("movix-keyframe-next")
        assert preview.program_playhead() == _at(40)
        assert preview.keyframe_control_enabled("movix-keyframe-next") is False
        preview.click_keyframe_control("movix-keyframe-previous")
        assert preview.program_playhead() == _at(30)

        # 6. A lane drag to an occupied frame is refused with zero side effects.
        preview.set_program_playhead(_at(30))
        frozen = session.observe()
        positions = preview.lane_positions()
        preview.drag_lane_point(positions[0][1], positions[1][1])
        after_conflict = session.observe()
        assert after_conflict.editing == frozen.editing
        assert after_conflict.state.project_revision == (
            frozen.state.project_revision
        )

        # 7. Escape drops an in-flight lane drag without writing the Project.
        frozen = session.observe()
        preview.press_lane_point(positions[0][1])
        preview.move_lane_pointer(positions[0][1] + 12.0)
        preview.escape_lane_drag()
        after_escape = session.observe()
        assert after_escape.editing == frozen.editing
        assert after_escape.state.project_revision == (
            frozen.state.project_revision
        )

        # 8. A successful move commits exactly once.
        entries_before = session.observe().editing.history.entry_count
        positions = preview.lane_positions()
        preview.drag_lane_point(positions[0][1] + 2.0, positions[0][1] + 12.0)
        after_move = session.observe()
        assert after_move.editing.history.entry_count == entries_before + 1

        # 9. Delete removes the hit point; the Inspector reflects the change.
        preview.select_keyframe_parameter(_PARAMETER.OPACITY)
        first_program_time = (
            _compositing(session).animation.opacity.keyframes[0].time
            + _clip(session).timeline_range.start
        )
        preview.set_program_playhead(first_program_time)
        preview.click_keyframe_control("movix-keyframe-delete")
        workspace.wait_for(
            lambda: len(_compositing(session).animation.opacity.keyframes) == 1,
            description="delete to remove one point",
            observe=lambda: len(
                _compositing(session).animation.opacity.keyframes
            ),
        )

        # 10. Undo/Redo round-trips the keyframe changes through history.
        tab = next(
            item for item in window.workspace.observe().tabs if item.is_current
        )
        project_session = window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        project_session.editing.undo(
            expected=session.observe().editing.version
        )
        assert len(_compositing(session).animation.opacity.keyframes) == 2
        project_session.editing.redo(
            expected=session.observe().editing.version
        )
        assert len(_compositing(session).animation.opacity.keyframes) == 1

        # 11. Reset is offered while the parameter is animated.
        assert preview.keyframe_control_enabled("movix-keyframe-reset") is True
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_keyframe_no_auto_key_is_refused(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "no_auto_key.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        preview.select_keyframe_parameter(_PARAMETER.OPACITY)
        preview.set_program_playhead(_at(30))
        preview.click_keyframe_control("movix-keyframe-add")
        workspace.wait_for(
            lambda: _compositing(session).animation is not None,
            description="one keyframe to exist",
            observe=lambda: _compositing(session).animation,
        )
        # Move away from the point and try a static value edit.
        preview.set_program_playhead(_at(48))
        frozen = session.observe()
        preview.set_keyframe_value("1/4", commit=True)
        after = session.observe()
        assert after.editing == frozen.editing
        assert after.state.project_revision == frozen.state.project_revision
        assert len(_compositing(session).animation.opacity.keyframes) == 1
        assert preview.keyframe_feedback_text() != ""
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_position_keyframe_uses_two_component_value(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "position_keyframe.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        preview.select_keyframe_parameter(_PARAMETER.POSITION)
        preview.set_program_playhead(_at(30))
        preview.set_keyframe_value("30, -12", commit=True)
        preview.click_keyframe_control("movix-keyframe-add")
        workspace.wait_for(
            lambda: _compositing(session).animation is not None
            and _compositing(session).animation.position is not None,
            description="position keyframe to commit",
            observe=lambda: _compositing(session).animation,
        )
        point = _compositing(session).animation.position.keyframes[0]
        assert point.value == PositionValue(Fraction(30), Fraction(-12))
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_keyframe_reset_requires_confirmation_then_commits_one_edit(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    from movix.ui.qt import WorkspaceWindow, _message_dialog

    path = _project(tmp_path / "reset_confirm.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        preview.select_keyframe_parameter(_PARAMETER.OPACITY)
        preview.set_program_playhead(_at(30))
        preview.click_keyframe_control("movix-keyframe-add")
        workspace.wait_for(
            lambda: _compositing(session).animation is not None,
            description="one keyframe to exist",
            observe=lambda: _compositing(session).animation,
        )
        baseline = session.observe()

        # Cancel first: the animation must be untouched.
        monkeypatch.setattr(
            _message_dialog._MessageDialog, "choose", staticmethod(lambda *a, **k: "cancel")
        )
        preview.click_keyframe_control("movix-keyframe-reset")
        assert session.observe().editing == baseline.editing
        assert _compositing(session).animation is not None

        # Confirm: one atomic edit removes the keyframes and restores default.
        monkeypatch.setattr(
            _message_dialog._MessageDialog, "choose", staticmethod(lambda *a, **k: "reset")
        )
        preview.click_keyframe_control("movix-keyframe-reset")
        workspace.wait_for(
            lambda: _compositing(session).animation is None,
            description="reset to drop the animation",
            observe=lambda: _compositing(session).animation,
        )
        after = session.observe()
        assert after.editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )
        assert _compositing(session).opacity == Fraction(1)
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_keyframes_survive_save_and_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "keyframe_save.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        preview.select_keyframe_parameter(_PARAMETER.OPACITY)
        for frame, value in ((30, "1"), (40, "1/2")):
            preview.set_program_playhead(_at(frame))
            preview.click_keyframe_control("movix-keyframe-add")
            workspace.wait_for(
                lambda: (
                    _compositing(session).animation is not None
                    and len(
                        _compositing(session).animation.opacity.keyframes
                    )
                    == (1 if frame == 30 else 2)
                ),
                description="keyframe to commit before save",
                observe=lambda: _compositing(session).animation,
            )
            preview.set_keyframe_value(value)
            workspace.wait_for(
                lambda expected=value: (
                    _compositing(session).animation.opacity.keyframes[-1].value
                    == Fraction(expected)
                ),
                description="keyframe value to commit",
                observe=lambda: (
                    _compositing(session).animation.opacity.keyframes[-1].value
                ),
            )
        preview.set_keyframe_interpolation(KeyframeInterpolation.EASE_IN)
        workspace.save_current_project()
        workspace.wait_for(
            lambda: not session.observe().state.is_dirty,
            description="Ctrl+S to save the animated project",
        )
        saved = _compositing(session).animation

        reopened = WorkspaceWindow()
        try:
            assert reopened.open_project(path) is not None
            reopened.resize(1_920, 1_080)
            reopened.show()
            qt_application.processEvents()
            restored = (
                _current_session(reopened)
                .observe()
                .project.timeline.get_clip("clip-v1")
                .compositing
            )
            assert restored is not None
            assert restored.animation is not None
            assert restored.animation.opacity.keyframes == (
                saved.opacity.keyframes
            )
        finally:
            reopened.close()
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_keyframe_editor_state_is_isolated_per_tab(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    first_path = _project(tmp_path / "tab_first.movix")
    second_path = _project(tmp_path / "tab_second.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, first, preview = _select(
            window, qt_application, first_path
        )
        preview.select_keyframe_parameter(_PARAMETER.OPACITY)
        preview.set_program_playhead(_at(30))
        preview.click_keyframe_control("movix-keyframe-add")
        workspace.wait_for(
            lambda: _compositing(first).animation is not None,
            description="first tab keyframe",
            observe=lambda: _compositing(first).animation,
        )
        first_projection = preview.keyframe_projection()
        assert first_projection is not None
        assert first_projection.parameter(_PARAMETER.OPACITY).is_on_keyframe

        assert window.open_project(second_path) is not None
        workspace.process_events()
        second = _current_session(window)
        second_timeline = workspace.timeline()
        second_timeline.select_clip("clip-v1")
        second_preview = workspace.preview()
        second_preview.select_keyframe_parameter(_PARAMETER.SCALE)
        second_compositing = (
            second.observe().project.timeline.get_clip("clip-v1").compositing
        )
        assert second_compositing is not None
        assert second_compositing.animation is None

        workspace.select_tab(0)
        workspace.process_events()
        restored = preview.keyframe_projection()
        assert restored is not None
        assert restored.parameter(_PARAMETER.OPACITY).keyframe_count == 1
        # The second tab never inherited the first tab's keyframe state.
        assert (
            second.observe().project.timeline.get_clip("clip-v1")
            .compositing.animation
            is None
        )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
