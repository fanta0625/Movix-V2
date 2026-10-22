"""Semantic UI acceptance for the Clip effect stack and static mask.

Drives the real Workspace Program Monitor effect controls through the semantic
Driver: add Blur/Crop, edit parameters, reorder, disable, add/reset/delete a
mask, monitor-only bypass, Undo/Redo and Save. The test never writes Project
state directly; every persistent change goes through the command bus and the
single unified history engine.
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
    BlurEffectParams,
    ClipEffectKind,
    EffectMask,
    EffectMaskShape,
    Project,
)
from tests.ui.test_clip_compositing_editor_semantic import (  # noqa: E402
    _current_session,
    _project,
    _select,
)


def _clip(session):
    return session.observe().project.timeline.get_clip("clip-v1")


def test_effect_stack_and_mask_acceptance(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _project(tmp_path / "effects.movix")
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        assert preview.effect_projection() is not None

        baseline = session.observe()
        workspace.open_library_tool("effects", "blur")
        discovered = session.observe()
        assert discovered.semantic_snapshot == baseline.semantic_snapshot
        assert discovered.state == baseline.state
        assert discovered.editing == baseline.editing
        preview.click_effect_add("blur")
        workspace.wait_for(
            lambda: len(_clip(session).effects) == 1,
            description="Add Blur to commit one effect entry",
            observe=lambda: len(_clip(session).effects),
        )
        after_add = session.observe()
        assert after_add.editing.history.entry_count == 1
        assert (
            after_add.state.project_revision
            == baseline.state.project_revision + 1
        )
        effect = _clip(session).effects[0]
        assert effect.kind is ClipEffectKind.BLUR
        assert effect.enabled is True
        assert effect.params == BlurEffectParams(Fraction(8))

        preview.set_effect_field("movix-effect-blur-radius", "6")
        workspace.wait_for(
            lambda: _clip(session).effects[0].params
            == BlurEffectParams(Fraction(6)),
            description="Blur radius field to commit the exact value",
            observe=lambda: _clip(session).effects[0].params,
        )
        effect_id = _clip(session).effects[0].id

        # A static mask can be added, edited, reset and deleted while the
        # associated effect and its parameters stay untouched.
        preview.click_effect_control("movix-effect-mask-set")
        workspace.wait_for(
            lambda: _clip(session).effects[0].mask is not None,
            description="Set Mask to attach one static mask",
            observe=lambda: _clip(session).effects[0].mask,
        )
        assert _clip(session).effects[0].mask == EffectMask()
        # The Program Monitor shows the selected mask's outline; it is
        # presentation-only and never enters the exported pixels.
        workspace.wait_for(
            lambda: len(preview.mask_overlay_points()) >= 4,
            description="mask outline to appear in the Program Monitor",
            observe=lambda: len(preview.mask_overlay_points()),
        )
        preview.set_effect_field("movix-effect-mask-width", "3/4")
        preview.click_effect_control("movix-effect-mask-set")
        workspace.wait_for(
            lambda: _clip(session).effects[0].mask
            == EffectMask(width=Fraction(3, 4)),
            description="Set Mask to commit the edited mask width",
            observe=lambda: _clip(session).effects[0].mask,
        )
        preview.click_effect_control("movix-effect-mask-reset")
        workspace.wait_for(
            lambda: _clip(session).effects[0].mask == EffectMask(),
            description="Reset Mask to restore defaults with the same shape",
            observe=lambda: _clip(session).effects[0].mask,
        )
        assert _clip(session).effects[0].params == BlurEffectParams(Fraction(6))
        preview.click_effect_control("movix-effect-mask-delete")
        workspace.wait_for(
            lambda: _clip(session).effects[0].mask is None,
            description="Delete Mask to keep the effect without a mask",
            observe=lambda: _clip(session).effects[0].mask,
        )
        assert _clip(session).effects[0].id == effect_id

        # Add Crop and reorder it before the Blur through the real move control.
        preview.click_effect_add("crop")
        workspace.wait_for(
            lambda: len(_clip(session).effects) == 2,
            description="Add Crop to commit a second entry",
            observe=lambda: len(_clip(session).effects),
        )
        preview.select_effect_row(1)
        preview.click_effect_control("movix-effect-move-up")
        workspace.wait_for(
            lambda: _clip(session).effects[0].kind is ClipEffectKind.CROP,
            description="move-up to reorder the persistent stack",
            observe=lambda: _clip(session).effects[0].kind,
        )
        # Persistent disable keeps the entry, parameters and identity.
        preview.select_effect_row(0)
        preview.click_effect_control("movix-effect-enabled")
        workspace.wait_for(
            lambda: _clip(session).effects[0].enabled is False,
            description="Enabled checkbox to persist a disabled entry",
            observe=lambda: _clip(session).effects[0].enabled,
        )

        # Monitor-only bypass must not dirty or advance the Project.
        frozen = session.observe()
        preview.select_effect_row(1)
        preview.click_effect_control("movix-effect-bypass")
        workspace.wait_for(
            lambda: (
                preview.effect_projection() is not None
                and preview.effect_projection().bypassed_effect_id
                == effect_id
            ),
            description="Bypass to publish a monitor-only comparison range",
        )
        assert session.observe().editing == frozen.editing
        assert session.observe().state == frozen.state
        preview.click_effect_control("movix-effect-bypass")
        workspace.wait_for(
            lambda: (
                preview.effect_projection() is not None
                and preview.effect_projection().bypassed_effect_id is None
            ),
            description="Bypass toggle to clear the comparison range",
        )

        # Undo/Redo cover the persistent stack and mask transactions.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _clip(session).effects[0].enabled is True,
            description="Undo to restore the persistent enabled state",
            observe=lambda: _clip(session).effects[0].enabled,
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _clip(session).effects[0].enabled is False,
            description="Redo to restore the disabled state",
            observe=lambda: _clip(session).effects[0].enabled,
        )

        # Save writes the exact stack and mask facts into the Project JSON.
        workspace.save_current_project()
        reopened = Project.load_json(path)
        clip = reopened.timeline.get_clip("clip-v1")
        assert [effect.kind for effect in clip.effects] == [
            ClipEffectKind.CROP,
            ClipEffectKind.BLUR,
        ]
        assert clip.effects[0].enabled is False
        assert clip.effects[1].params == BlurEffectParams(Fraction(6))
        assert clip.effects[1].mask is None
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
