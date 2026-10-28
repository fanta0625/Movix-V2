"""Chroma key editing through the one unified Project history.

FXK-UC-004 adds the key as a normal entry of the existing ordered effect
stack, so add / parameter change / reset / enable / remove remain the single
`AddClipEffectEdit` + `SetClipEffect*Edit` family: one submission is one
history transaction, an equal value is a no-op and a locked Track rejects the
whole candidate with zero side effects.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    ChromaKeyEffectParams,
    ClipEffect,
    ClipEffectKind,
    default_effect_params,
)
from movix.editing import (
    AddClipEffectEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    ProjectEditingErrorCode,
    RemoveClipEffectEdit,
    SetClipEffectEnabledEdit,
    SetClipEffectParamsEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_compositing_edit import _project


def _execute(session, operation, *, name="Clip chroma key"):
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


def _key(effect_id: str = "effect-key") -> ClipEffect:
    return ClipEffect(
        effect_id,
        ClipEffectKind.CHROMA_KEY,
        ChromaKeyEffectParams(),
    )


def test_add_key_is_one_history_transaction() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    result = _execute(session, AddClipEffectEdit("clip-v1", _key()))
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert _clip(session).effects == (_key(),)
    assert (
        after.editing.version.project_revision
        > before.editing.version.project_revision
    )
    assert after.state.is_dirty is True

    session.editing.undo(expected=session.observe().editing.version)
    assert _clip(session).effects == ()
    session.editing.redo(expected=session.observe().editing.version)
    assert _clip(session).effects == (_key(),)


def test_key_parameter_change_and_equal_value_no_op() -> None:
    _, session = stage_session(project=_project())
    _execute(session, AddClipEffectEdit("clip-v1", _key()))
    candidate = ChromaKeyEffectParams(
        key_red=Fraction(1, 5),
        key_green=Fraction(4, 5),
        key_blue=Fraction(0),
        similarity=Fraction(1, 3),
        feather=Fraction(1, 4),
    )
    result = _execute(
        session,
        SetClipEffectParamsEdit("clip-v1", "effect-key", candidate),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _clip(session).effect("effect-key").params == candidate

    baseline = session.observe()
    same = _execute(
        session,
        SetClipEffectParamsEdit("clip-v1", "effect-key", candidate),
    )
    assert same.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.version == baseline.editing.version


def test_reset_restores_the_documented_default_key() -> None:
    _, session = stage_session(project=_project())
    _execute(session, AddClipEffectEdit("clip-v1", _key()))
    _execute(
        session,
        SetClipEffectParamsEdit(
            "clip-v1",
            "effect-key",
            ChromaKeyEffectParams(similarity=Fraction(9, 10)),
        ),
    )
    result = _execute(
        session,
        SetClipEffectParamsEdit(
            "clip-v1",
            "effect-key",
            default_effect_params(ClipEffectKind.CHROMA_KEY),
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _clip(session).effect("effect-key").params == (
        ChromaKeyEffectParams()
    )


def test_disable_and_remove_keep_the_same_identity_rules() -> None:
    _, session = stage_session(project=_project())
    _execute(session, AddClipEffectEdit("clip-v1", _key()))
    _execute(
        session,
        SetClipEffectEnabledEdit("clip-v1", "effect-key", False),
    )
    assert _clip(session).effect("effect-key").enabled is False
    result = _execute(
        session, RemoveClipEffectEdit("clip-v1", "effect-key")
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _clip(session).effects == ()


def test_locked_track_rejects_the_whole_candidate_without_side_effects() -> None:
    _, session = stage_session(project=_project())
    result = _execute(
        session,
        SetTrackLockEdit("track-v1", True),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    locked = session.observe()
    rejected = _execute(session, AddClipEffectEdit("clip-v1", _key()))
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    after = session.observe()
    assert after.editing.version == locked.editing.version
    assert _clip(session).effects == ()
