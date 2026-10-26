"""Semantic acceptance for the visual Crop mode (FXK-UC-001).

Drives the real Workspace: one explicitly selected Crop entry is edited on the
Program Monitor by dragging its edges/corners with real Qt mouse events. The
drag only ever publishes the session-only monitor draft, the release is the
single history transaction, Escape restores the accepted picture, and an entry
that does not participate at the current frame is refused instead of edited.

Persistence, Undo/Redo and Save/Reopen are asserted through the same command
bus the user drives; no test writes Project state directly.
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
    ClipEffectKind,
    CropEffectParams,
    Project,
)
from tests.ui.test_clip_compositing_editor_semantic import (  # noqa: E402
    _project,
    _select,
)

_CROP_LEFT = "movix-effect-crop-left"
_CROP_RIGHT = "movix-effect-crop-right"
_EDIT_RATE_DENOMINATOR = 25


def _clip(session: object):
    return session.observe().project.timeline.get_clip("clip-v1")


def _crop(session: object) -> CropEffectParams:
    effect = _clip(session).effects[0]
    assert effect.kind is ClipEffectKind.CROP
    params = effect.params
    assert isinstance(params, CropEffectParams)
    return params


def _add_crop(workspace, preview, session) -> str:
    """Add one Crop entry through the real Inspector button."""

    workspace.open_inspector_page("effects")
    preview.click_effect_add("crop")
    workspace.wait_for(
        lambda: len(_clip(session).effects) == 1,
        description="Add Crop to commit one stack entry",
        observe=lambda: len(_clip(session).effects),
    )
    workspace.wait_for(
        lambda: preview.crop_mode_active() and preview.crop_drag_enabled(),
        description="the new Crop entry to enter canvas crop mode",
        observe=preview.crop_mode_active,
    )
    return _clip(session).effects[0].id


def _display_scale(label) -> tuple[float, float, float]:
    """Return the canvas box origin and display scale of the Program canvas.

    The test derives the widget position of a normalized source point from the
    published geometry manually; it never asks the production geometry for its
    own expected value.
    """

    box = label.canvas_rect()
    canvas_width = 1_920.0 * 1.0
    return box.x(), box.y(), box.width() / canvas_width


def _expected_left_handle_widget_point(
    preview, label, normalized_x: float
) -> tuple[float, float]:
    transform = preview.composition_projection().transform
    origin_x, origin_y, scale = _display_scale(label)
    center_x = 1_920.0 / 2.0 + float(transform.position_x)
    center_y = 1_080.0 / 2.0 + float(transform.position_y)
    local_x = (normalized_x - 0.5) * 1_920.0 * float(transform.scale)
    return (
        origin_x + (center_x + local_x) * scale,
        origin_y + center_y * scale,
    )


def test_visual_crop_drag_previews_commits_and_restores(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "visual_crop.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        label = preview._composition_label()
        effect_id = _add_crop(workspace, preview, session)
        baseline = session.observe()
        assert baseline.editing.history.entry_count == 1
        assert _crop(session) == CropEffectParams()

        # The crop mode draws one rectangle and eight draggable handles that
        # belong to the accepted entry.
        assert preview.crop_mode_active() is True
        assert len(preview.crop_frame_points()) == 4
        assert len(preview.crop_handle_points()) == 8
        assert preview.crop_feedback_text()

        # 1. Drag the left edge to the source center: preview only until release.
        start_x, start_y = preview.crop_handle_point("left")
        target_x, target_y = _expected_left_handle_widget_point(
            preview, label, 0.5
        )
        preview.press_crop_handle("left")
        assert preview.is_dragging_crop() is True
        preview.move_crop_handle_to(target_x, target_y)
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state
        draft = preview.crop_draft_params()
        assert draft is not None
        assert draft.left > Fraction(1, 2) - Fraction(1, 100)
        assert draft.left < Fraction(1, 2) + Fraction(1, 100)
        # The exact numeric fields show the same candidate the pixels show.
        assert preview.effect_field_text(_CROP_LEFT).startswith(
            str(draft.left.numerator)
        )

        preview.release_crop_handle(target_x, target_y)
        workspace.wait_for(
            lambda: _crop(session).left > Fraction(1, 2) - Fraction(1, 100),
            description="the Crop release to commit one exact inset",
            observe=lambda: _crop(session).left,
        )
        after_release = session.observe()
        assert after_release.editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )
        assert after_release.state.project_revision == (
            baseline.state.project_revision + 1
        )
        assert preview.crop_draft_params() is None
        assert _clip(session).effects[0].id == effect_id
        assert _clip(session).effects[0].kind is ClipEffectKind.CROP

        # 2. Escape drops a further gesture and restores the accepted window.
        accepted = _crop(session)
        preview.press_crop_handle("left")
        preview.move_crop_handle_to(
            *_expected_left_handle_widget_point(preview, label, 0.9)
        )
        assert preview.crop_draft_params() is not None
        preview.escape_crop_drag()
        assert preview.is_dragging_crop() is False
        assert preview.crop_draft_params() is None
        assert _crop(session) == accepted
        assert session.observe().editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )

        # 3. Typed insets and the canvas edit the same entry: the drawn window
        # follows the accepted numeric value after its own commit.
        preview.set_effect_field(_CROP_RIGHT, "1/4")
        workspace.wait_for(
            lambda: _crop(session).right == Fraction(1, 4),
            description="typed inset to commit on the selected Crop entry",
            observe=lambda: _crop(session).right,
        )
        window_points = preview.crop_frame_points()
        assert len(window_points) == 4
        assert _clip(session).effects[0].id == effect_id

        # 4. Undo/Redo and Save/Reopen keep the exact insets.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _crop(session).right == Fraction(0),
            description="Undo to restore the previous Crop insets",
            observe=lambda: _crop(session).right,
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _crop(session).right == Fraction(1, 4),
            description="Redo to restore the committed Crop insets",
            observe=lambda: _crop(session).right,
        )
        workspace.save_current_project()
        reopened = Project.load_json(path)
        clip = reopened.timeline.get_clip("clip-v1")
        assert clip.effects[0].params == _crop(session)
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_inactive_crop_entry_is_refused_not_silently_moved(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "visual_crop_inactive.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        _add_crop(workspace, preview, session)
        accepted = session.observe()

        # Persistently disabling the entry keeps it in the stack but removes it
        # from this frame, so the canvas refuses to drag it.
        preview.click_effect_control("movix-effect-enabled")
        workspace.wait_for(
            lambda: _clip(session).effects[0].enabled is False,
            description="Enabled checkbox to persist a disabled Crop",
            observe=lambda: _clip(session).effects[0].enabled,
        )
        workspace.wait_for(
            lambda: preview.crop_mode_active()
            and not preview.crop_drag_enabled(),
            description="crop mode to stay bound but stop accepting drags",
            observe=preview.crop_drag_enabled,
        )
        assert preview.crop_feedback_text()
        disabled = session.observe()

        start_x, start_y = preview.crop_handle_point("left")
        preview.press_crop_handle("left")
        preview.move_crop_handle_to(start_x + 60.0, start_y)
        preview.release_crop_handle(start_x + 60.0, start_y)
        assert preview.is_dragging_crop() is False
        # Zero side effects: no history, revision, insets or transform change.
        assert session.observe().editing == disabled.editing
        assert session.observe().state == disabled.state
        assert _clip(session).effects[0].params == CropEffectParams()
        assert _clip(session).compositing.transform == (
            accepted.project.timeline.get_clip("clip-v1").compositing.transform
        )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
