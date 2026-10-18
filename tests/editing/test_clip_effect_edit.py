"""Clip effect-stack / mask editing through the unified Project history."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    BlurEffectParams,
    ClipEffect,
    ClipEffectKind,
    CropEffectParams,
    EffectMask,
    EffectMaskShape,
    SharpenEffectParams,
)
from movix.editing import (
    AddClipEffectEdit,
    MoveClipEffectEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    ProjectEditingErrorCode,
    RemoveClipEffectEdit,
    RemoveClipEffectMaskEdit,
    SetClipEffectEnabledEdit,
    SetClipEffectMaskEdit,
    SetClipEffectParamsEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_compositing_edit import (
    _audio_only_project,
    _project,
)


def _execute(session, operation, *, name="Clip effect"):
    observation = session.observe()
    return session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(operation,),
            name=name,
        )
    )


def _clip(session):
    return session.observe().project.timeline.get_clip("clip-v1")


def _effect(session, effect_id: str):
    return _clip(session).effect(effect_id)


def _blur(effect_id: str = "effect-blur", mask=None) -> ClipEffect:
    return ClipEffect(
        effect_id,
        ClipEffectKind.BLUR,
        BlurEffectParams(Fraction(4)),
        mask=mask,
    )


def test_add_effect_commits_one_history_entry_and_dirty() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    result = _execute(session, AddClipEffectEdit("clip-v1", _blur()))
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert _clip(session).effects == (_blur(),)
    assert after.editing.history.entry_count == 1
    assert (
        after.editing.version.project_revision
        == before.editing.version.project_revision + 1
    )
    assert after.state.is_dirty


def test_add_duplicate_identity_is_rejected_without_side_effects() -> None:
    _, session = stage_session(project=_project())
    assert (
        _execute(session, AddClipEffectEdit("clip-v1", _blur()))
    ).status is ProjectEditStatus.COMMITTED
    before = session.observe()
    result = _execute(session, AddClipEffectEdit("clip-v1", _blur()))
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == "duplicate_id"
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history.entry_count == before.editing.history.entry_count


def test_parameter_enable_and_order_are_persistent_and_exact() -> None:
    _, session = stage_session(project=_project())
    _execute(session, AddClipEffectEdit("clip-v1", _blur("a")))
    _execute(
        session,
        AddClipEffectEdit(
            "clip-v1",
            ClipEffect("b", ClipEffectKind.SHARPEN, SharpenEffectParams(Fraction(1))),
        ),
    )
    assert [effect.id for effect in _clip(session).effects] == ["a", "b"]
    assert (
        _execute(
            session,
            SetClipEffectParamsEdit(
                "clip-v1", "a", BlurEffectParams(Fraction(9))
            ),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _execute(
            session, SetClipEffectEnabledEdit("clip-v1", "a", False)
        ).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _execute(
            session, MoveClipEffectEdit("clip-v1", "a", 1)
        ).status
        is ProjectEditStatus.COMMITTED
    )
    effects = _clip(session).effects
    assert [effect.id for effect in effects] == ["b", "a"]
    assert effects[1].enabled is False
    assert effects[1].params == BlurEffectParams(Fraction(9))
    assert effects[1].mask is None


def test_identity_operations_are_no_op() -> None:
    _, session = stage_session(project=_project())
    _execute(session, AddClipEffectEdit("clip-v1", _blur()))
    before = session.observe()
    for operation in (
        SetClipEffectParamsEdit("clip-v1", "effect-blur", BlurEffectParams(Fraction(4))),
        SetClipEffectEnabledEdit("clip-v1", "effect-blur", True),
        MoveClipEffectEdit("clip-v1", "effect-blur", 0),
        RemoveClipEffectMaskEdit("clip-v1", "effect-blur"),
    ):
        result = _execute(session, operation)
        assert result.status is ProjectEditStatus.NO_OP
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history.entry_count == before.editing.history.entry_count


def test_mask_set_reset_remove_and_effect_reset_preserve_semantics() -> None:
    _, session = stage_session(project=_project())
    _execute(
        session,
        AddClipEffectEdit(
            "clip-v1",
            _blur(
                mask=EffectMask(
                    EffectMaskShape.ELLIPSE,
                    center_x=Fraction(1, 4),
                    center_y=Fraction(3, 4),
                    width=Fraction(1, 2),
                    height=Fraction(1, 3),
                    feather=Fraction(1, 5),
                    invert=True,
                )
            ),
        ),
    )
    mask = _effect(session, "effect-blur").mask
    assert mask is not None
    # Reset Effect restores parameters and keeps the complete mask.
    assert (
        _execute(
            session,
            SetClipEffectParamsEdit(
                "clip-v1", "effect-blur", BlurEffectParams(Fraction(8))
            ),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    assert _effect(session, "effect-blur").mask == mask
    # Reset Mask keeps shape/identity and restores documented defaults.
    assert (
        _execute(
            session,
            SetClipEffectMaskEdit(
                "clip-v1",
                "effect-blur",
                EffectMask(shape=mask.shape),
            ),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    reset = _effect(session, "effect-blur").mask
    assert reset == EffectMask(shape=EffectMaskShape.ELLIPSE)
    # Delete Mask keeps the effect, its params, enabled state and order.
    before = _effect(session, "effect-blur")
    assert (
        _execute(
            session, RemoveClipEffectMaskEdit("clip-v1", "effect-blur")
        ).status
        is ProjectEditStatus.COMMITTED
    )
    after_effect = _effect(session, "effect-blur")
    assert after_effect.mask is None
    assert after_effect.params == before.params
    assert after_effect.enabled == before.enabled
    assert _clip(session).effects[0].id == "effect-blur"


def test_delete_effect_removes_mask_and_undo_restores_both() -> None:
    _, session = stage_session(project=_project())
    _execute(
        session,
        AddClipEffectEdit(
            "clip-v1", _blur(mask=EffectMask())
        ),
    )
    result = _execute(
        session, RemoveClipEffectEdit("clip-v1", "effect-blur")
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _clip(session).effects == ()
    undone = session.editing.undo(
        expected=session.observe().editing.version
    )
    assert undone.status is ProjectEditStatus.COMMITTED
    effects = _clip(session).effects
    assert len(effects) == 1
    assert effects[0].id == "effect-blur"
    assert effects[0].mask == EffectMask()
    redone = session.editing.redo(
        expected=session.observe().editing.version
    )
    assert redone.status is ProjectEditStatus.COMMITTED
    assert _clip(session).effects == ()


def test_crop_rejects_mask_and_unknown_effect_ids() -> None:
    _, session = stage_session(project=_project())
    _execute(
        session,
        AddClipEffectEdit(
            "clip-v1",
            ClipEffect("crop", ClipEffectKind.CROP, CropEffectParams()),
        ),
    )
    before = session.observe()
    unsupported = _execute(
        session,
        SetClipEffectMaskEdit("clip-v1", "crop", EffectMask()),
    )
    assert unsupported.status is ProjectEditStatus.REJECTED
    assert unsupported.error is not None
    assert unsupported.error.cause_code == "unsupported_operation"
    missing = _execute(
        session,
        SetClipEffectEnabledEdit("clip-v1", "missing", False),
    )
    assert missing.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.editing.version == before.editing.version


def test_locked_and_audio_only_targets_reject_with_zero_side_effects() -> None:
    _, session = stage_session(project=_project())
    _execute(session, SetTrackLockEdit("track-v1", True))
    before = session.observe()
    locked = _execute(session, AddClipEffectEdit("clip-v1", _blur()))
    assert locked.status is ProjectEditStatus.REJECTED
    assert locked.error is not None
    assert locked.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    assert session.observe().editing.version == before.editing.version

    _, audio_session = stage_session(project=_audio_only_project())
    audio_before = audio_session.observe()
    rejected = _execute(
        audio_session, AddClipEffectEdit("clip-a1", _blur())
    )
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.details.get("reason") == "clip_has_no_video_element"
    assert audio_session.observe().editing.version == audio_before.editing.version

def test_two_sessions_keep_effect_stacks_isolated() -> None:
    _, first = stage_session(project=_project(), suffix="fx-a")
    _, second = stage_session(project=_project(), suffix="fx-b")
    _execute(first, AddClipEffectEdit("clip-v1", _blur("first-blur")))
    _execute(
        second,
        AddClipEffectEdit(
            "clip-v1",
            ClipEffect("second-crop", ClipEffectKind.CROP, CropEffectParams()),
        ),
    )
    assert [effect.id for effect in _clip(first).effects] == ["first-blur"]
    assert [effect.id for effect in _clip(second).effects] == ["second-crop"]
    first.editing.undo(expected=first.observe().editing.version)
    assert _clip(first).effects == ()
    assert [effect.id for effect in _clip(second).effects] == ["second-crop"]
    assert second.observe().editing.history.entry_count == 1
