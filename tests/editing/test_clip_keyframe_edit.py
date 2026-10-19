"""Keyframe editing through the shared history engine (FXK-REQ-089..092).

Owner: ``movix.editing``. Every assertion runs against the real app
``ProjectSession`` so one history entry, one revision advance, dirty/baseline,
no-op, Undo/Redo, locked and stale zero-side-effect policy are covered.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AnimatableParameter,
    ClipCompositing,
    ClipTransform,
    KeyframeInterpolation,
    PositionKeyframe,
    PositionValue,
    ScalarKeyframe,
    Time,
)
from movix.editing import (
    AddClipKeyframeEdit,
    MoveClipKeyframeEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    ProjectEditingErrorCode,
    RemoveClipKeyframeEdit,
    ResetClipCompositingEdit,
    SetClipKeyframeInterpolationEdit,
    SetTrackLockEdit,
    UpdateClipKeyframeEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_compositing_edit import _project


def t(value: int) -> Time:
    return Time(value, 30)


def _execute(session, operation, *, expected=None, name="Keyframe Edit"):
    observation = session.observe()
    version = observation.editing.version if expected is None else expected
    return session.editing.execute(
        ProjectEditRequest(
            expected=version,
            operations=(operation,),
            name=name,
        )
    )


def _compositing(session) -> ClipCompositing:
    clip = session.observe().project.timeline.get_clip("clip-v1")
    assert clip.compositing is not None
    return clip.compositing


def _add_opacity_point(session, frame: int, value: Fraction):
    return AddClipKeyframeEdit(
        "clip-v1",
        AnimatableParameter.OPACITY,
        ScalarKeyframe(f"kf-{frame}", t(frame), value),
    )


def test_add_first_keyframe_records_current_value_and_commits_one_entry() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    result = _execute(session, _add_opacity_point(session, 2, Fraction(1)))

    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    compositing = _compositing(session)
    assert compositing.animation is not None
    track = compositing.animation.opacity
    assert track is not None
    assert track.keyframes[0].value == Fraction(1)
    # The evaluated value at the first point does not jump.
    assert compositing.evaluate_opacity(t(2)) == compositing.opacity
    assert after.editing.history.entry_count == 1
    assert after.editing.history.cursor == 1
    assert after.state.is_dirty
    assert (
        after.editing.version.project_revision
        == before.editing.version.project_revision + 1
    )


def test_add_collision_at_same_local_time_is_rejected_without_side_effects() -> None:
    _, session = stage_session(project=_project())
    assert (
        _execute(session, _add_opacity_point(session, 2, Fraction(1))).status
        is ProjectEditStatus.COMMITTED
    )
    before = session.observe()
    result = _execute(session, _add_opacity_point(session, 2, Fraction(0)))

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == "duplicate_id"
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history.entry_count == before.editing.history.entry_count
    assert after.state.is_dirty == before.state.is_dirty


def test_update_and_move_and_interpolation_commit_separate_entries() -> None:
    _, session = stage_session(project=_project())
    assert (
        _execute(session, _add_opacity_point(session, 2, Fraction(1))).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _execute(session, _add_opacity_point(session, 20, Fraction(0))).status
        is ProjectEditStatus.COMMITTED
    )
    first_id = _compositing(session).animation.opacity.keyframes[0].id

    assert (
        _execute(
            session,
            UpdateClipKeyframeEdit(
                "clip-v1", AnimatableParameter.OPACITY, first_id, Fraction(1, 2)
            ),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _execute(
            session,
            SetClipKeyframeInterpolationEdit(
                "clip-v1",
                AnimatableParameter.OPACITY,
                first_id,
                KeyframeInterpolation.EASE_IN,
            ),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _execute(
            session,
            MoveClipKeyframeEdit(
                "clip-v1", AnimatableParameter.OPACITY, first_id, t(4)
            ),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    track = _compositing(session).animation.opacity
    assert track is not None
    assert track.keyframes[0].time == t(4)
    assert track.keyframes[0].value == Fraction(1, 2)
    assert track.keyframes[0].interpolation is KeyframeInterpolation.EASE_IN
    assert session.observe().editing.history.entry_count == 5


def test_move_onto_occupied_time_is_rejected() -> None:
    _, session = stage_session(project=_project())
    assert (
        _execute(session, _add_opacity_point(session, 2, Fraction(1))).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _execute(session, _add_opacity_point(session, 20, Fraction(0))).status
        is ProjectEditStatus.COMMITTED
    )
    track = _compositing(session).animation.opacity
    assert track is not None
    first_id = track.keyframes[0].id
    before = session.observe()
    result = _execute(
        session,
        MoveClipKeyframeEdit(
            "clip-v1", AnimatableParameter.OPACITY, first_id, t(20)
        ),
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == "duplicate_id"
    assert session.observe().editing.version == before.editing.version


def test_remove_last_keyframe_keeps_value_static_and_undo_restores() -> None:
    _, session = stage_session(project=_project())
    point = ScalarKeyframe("kf-only", t(10), Fraction(1, 4))
    assert (
        _execute(
            session,
            AddClipKeyframeEdit("clip-v1", AnimatableParameter.OPACITY, point),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    compositing = _compositing(session)
    assert compositing.evaluate_opacity(t(50)) == Fraction(1, 4)

    result = _execute(
        session,
        RemoveClipKeyframeEdit(
            "clip-v1", AnimatableParameter.OPACITY, "kf-only"
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = _compositing(session)
    assert after.animation is None
    assert after.opacity == Fraction(1, 4)
    assert after.evaluate_opacity(t(50)) == Fraction(1, 4)

    session.editing.undo(expected=session.observe().editing.version)
    restored = _compositing(session)
    assert restored.animation is not None
    assert restored.animation.opacity is not None
    assert restored.animation.opacity.keyframes[0].id == "kf-only"


def test_reset_transform_removes_only_transform_animation() -> None:
    _, session = stage_session(project=_project())
    assert (
        _execute(
            session,
            AddClipKeyframeEdit(
                "clip-v1",
                AnimatableParameter.POSITION,
                PositionKeyframe("pos", t(0), PositionValue(Fraction(10), Fraction(0))),
            ),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _execute(session, _add_opacity_point(session, 0, Fraction(1, 2))).status
        is ProjectEditStatus.COMMITTED
    )
    result = _execute(
        session,
        ResetClipCompositingEdit(
            "clip-v1",
            (
                AnimatableParameter.POSITION,
                AnimatableParameter.SCALE,
                AnimatableParameter.ROTATION,
            ),
        ),
        name="Reset Transform",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    compositing = _compositing(session)
    assert compositing.animation is not None
    assert compositing.animation.position is None
    assert compositing.animation.opacity is not None
    assert compositing.transform == ClipTransform()
    assert compositing.opacity == Fraction(1)


def test_reset_opacity_removes_only_opacity_animation() -> None:
    _, session = stage_session(project=_project())
    assert (
        _execute(
            session,
            AddClipKeyframeEdit(
                "clip-v1",
                AnimatableParameter.SCALE,
                ScalarKeyframe("s", t(0), Fraction(2)),
            ),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _execute(session, _add_opacity_point(session, 0, Fraction(1, 2))).status
        is ProjectEditStatus.COMMITTED
    )
    result = _execute(
        session,
        ResetClipCompositingEdit(
            "clip-v1", (AnimatableParameter.OPACITY,)
        ),
        name="Reset Clip Opacity",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    compositing = _compositing(session)
    assert compositing.animation is not None
    assert compositing.animation.opacity is None
    assert compositing.animation.scale is not None
    assert compositing.opacity == Fraction(1)
    assert compositing.evaluate_transform(t(0)).scale == Fraction(2)


def test_no_op_reset_does_not_create_history_or_dirty() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    result = _execute(
        session,
        ResetClipCompositingEdit("clip-v1", (AnimatableParameter.OPACITY,)),
    )

    assert result.status is ProjectEditStatus.NO_OP
    after = session.observe()
    assert after.editing.history.entry_count == 0
    assert after.editing.version == before.editing.version
    assert after.state.is_dirty is False


def test_locked_track_rejects_keyframe_edit_without_side_effects() -> None:
    _, session = stage_session(project=_project())
    assert (
        _execute(session, SetTrackLockEdit("track-v1", True)).status
        is ProjectEditStatus.COMMITTED
    )
    before = session.observe()
    result = _execute(session, _add_opacity_point(session, 2, Fraction(1)))

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.state.is_dirty == before.state.is_dirty


def test_stale_revision_rejects_keyframe_edit_without_side_effects() -> None:
    _, session = stage_session(project=_project())
    stale = session.observe().editing.version
    assert (
        _execute(session, _add_opacity_point(session, 2, Fraction(1))).status
        is ProjectEditStatus.COMMITTED
    )
    before = session.observe()
    result = _execute(
        session,
        AddClipKeyframeEdit(
            "clip-v1",
            AnimatableParameter.SCALE,
            ScalarKeyframe("new", t(1), Fraction(2)),
        ),
        expected=stale,
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history.entry_count == before.editing.history.entry_count


@pytest.mark.parametrize(
    "operation",
    [
        RemoveClipKeyframeEdit(
            "clip-v1", AnimatableParameter.OPACITY, "missing"
        ),
        SetClipKeyframeInterpolationEdit(
            "clip-v1",
            AnimatableParameter.OPACITY,
            "missing",
            KeyframeInterpolation.LINEAR,
        ),
    ],
)
def test_missing_target_is_rejected_before_history(operation) -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    result = _execute(session, operation)
    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history.entry_count == 0
