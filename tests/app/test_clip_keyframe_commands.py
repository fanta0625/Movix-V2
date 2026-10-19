"""Keyframe commands through the real Workspace Command Router.

Owner: ``movix.app``. These tests drive the formal ``WorkspaceCommandRouter``
so the six keyframe operations have a real production consumer: explicit
target identity, revision binding, edit-frame snapping, no-auto-key, locked
Track, stale and failure zero side effects.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    AddClipKeyframeCommandPayload,
    CommandId,
    CommandResultStatus,
    FocusScope,
    MoveClipKeyframeCommandPayload,
    RemoveClipKeyframeCommandPayload,
    ResetClipCompositingCommandPayload,
    SetTrackLockCommandPayload,
    SetClipKeyframeInterpolationCommandPayload,
    UpdateClipKeyframeCommandPayload,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.core import (
    AnimatableParameter,
    FrameRate,
    KeyframeInterpolation,
    PositionValue,
    Time,
)
from movix.editing import ProjectEditStatus

from .test_workspace_commands import _open_compiled


def _rate(project) -> FrameRate:
    return project.sequence.program_settings.edit_rate


def _stage(tmp_path: Path):
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / "clip-keyframes.movix")
    target = router.snapshot().current_target
    assert target is not None
    router.update_interaction(target=target, focus_scope=FocusScope.PREVIEW)
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    project = session.observe().project
    clip = next(
        clip
        for track in project.timeline.tracks
        for clip in track.items
        if clip.compositing is not None
    )
    return workspace, router, session, clip


def _dispatch(router: WorkspaceCommandRouter, command_id: CommandId, payload):
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"{command_id.value}-{snapshot.command_revision}",
            command_id,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=payload,
        )
    )


def _compositing(session, clip_id):
    return session.observe().project.timeline.get_clip(clip_id).compositing


def test_add_keyframe_snaps_to_edit_frame_and_commits_one_entry(
    tmp_path: Path,
) -> None:
    _, router, session, clip = _stage(tmp_path)
    before = session.observe()
    rate = _rate(before.project)
    # A playhead deliberately off the frame grid must snap to the nearest frame.
    at = Time(1, 1) + Time(1, 7)
    result = _dispatch(
        router,
        CommandId.EDIT_ADD_CLIP_KEYFRAME,
        AddClipKeyframeCommandPayload(
            clip.id, AnimatableParameter.OPACITY, at, Fraction(1, 2)
        ),
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    compositing = _compositing(session, clip.id)
    assert compositing.animation is not None
    track = compositing.animation.opacity
    assert track is not None
    point = track.keyframes[0]
    absolute = clip.timeline_range.start + point.time
    assert rate.is_aligned(absolute)
    assert point.value == Fraction(1, 2)
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1
    assert after.state.is_dirty


def test_second_add_at_the_same_frame_is_rejected_without_side_effects(
    tmp_path: Path,
) -> None:
    _, router, session, clip = _stage(tmp_path)
    at = Time(1, 1)
    assert (
        _dispatch(
            router,
            CommandId.EDIT_ADD_CLIP_KEYFRAME,
            AddClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.OPACITY, at, Fraction(1)
            ),
        ).status
        is CommandResultStatus.EXECUTED
    )
    before = session.observe()
    result = _dispatch(
        router,
        CommandId.EDIT_ADD_CLIP_KEYFRAME,
        AddClipKeyframeCommandPayload(
            clip.id, AnimatableParameter.OPACITY, at, Fraction(0)
        ),
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.owner_error is not None
    assert result.owner_error.details == (("cause_code", "duplicate_id"),)
    after = session.observe()
    assert after.state == before.state
    assert after.editing == before.editing


def test_add_outside_the_clip_range_is_blocked(tmp_path: Path) -> None:
    _, router, session, clip = _stage(tmp_path)
    before = session.observe()
    result = _dispatch(
        router,
        CommandId.EDIT_ADD_CLIP_KEYFRAME,
        AddClipKeyframeCommandPayload(
            clip.id,
            AnimatableParameter.OPACITY,
            clip.timeline_range.end + Time(1, 1),
            Fraction(1),
        ),
    )

    assert result.status is CommandResultStatus.REJECTED
    after = session.observe()
    assert after.state == before.state
    assert after.editing.history.entry_count == before.editing.history.entry_count


def test_update_move_interpolation_and_delete_are_separate_transactions(
    tmp_path: Path,
) -> None:
    _, router, session, clip = _stage(tmp_path)
    assert (
        _dispatch(
            router,
            CommandId.EDIT_ADD_CLIP_KEYFRAME,
            AddClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.OPACITY, Time(1, 1), Fraction(1)
            ),
        ).status
        is CommandResultStatus.EXECUTED
    )
    assert (
        _dispatch(
            router,
            CommandId.EDIT_ADD_CLIP_KEYFRAME,
            AddClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.OPACITY, Time(2, 1), Fraction(0)
            ),
        ).status
        is CommandResultStatus.EXECUTED
    )
    track = _compositing(session, clip.id).animation.opacity
    assert track is not None
    first_id = track.keyframes[0].id

    assert (
        _dispatch(
            router,
            CommandId.EDIT_UPDATE_CLIP_KEYFRAME,
            UpdateClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.OPACITY, first_id, Fraction(3, 4)
            ),
        ).project_edit_result.status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _dispatch(
            router,
            CommandId.EDIT_SET_CLIP_KEYFRAME_INTERPOLATION,
            SetClipKeyframeInterpolationCommandPayload(
                clip.id,
                AnimatableParameter.OPACITY,
                first_id,
                KeyframeInterpolation.EASE_IN_OUT,
            ),
        ).project_edit_result.status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _dispatch(
            router,
            CommandId.EDIT_MOVE_CLIP_KEYFRAME,
            MoveClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.OPACITY, first_id, Time(3, 2)
            ),
        ).project_edit_result.status
        is ProjectEditStatus.COMMITTED
    )
    moved = _compositing(session, clip.id).animation.opacity.keyframes[0]
    rate = _rate(session.observe().project)
    expected_at = Time.frames(
        round(Fraction(3, 2) * Fraction(rate.numerator, rate.denominator)),
        rate,
    )
    assert moved.time == expected_at - clip.timeline_range.start
    assert rate.is_aligned(clip.timeline_range.start + moved.time)
    assert moved.value == Fraction(3, 4)
    assert moved.interpolation is KeyframeInterpolation.EASE_IN_OUT
    assert session.observe().editing.history.entry_count == 5

    assert (
        _dispatch(
            router,
            CommandId.EDIT_REMOVE_CLIP_KEYFRAME,
            RemoveClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.OPACITY, first_id
            ),
        ).project_edit_result.status
        is ProjectEditStatus.COMMITTED
    )
    assert session.observe().editing.history.entry_count == 6


def test_position_keyframes_use_the_two_component_value(tmp_path: Path) -> None:
    _, router, session, clip = _stage(tmp_path)
    value = PositionValue(Fraction(30), Fraction(-12))
    assert (
        _dispatch(
            router,
            CommandId.EDIT_ADD_CLIP_KEYFRAME,
            AddClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.POSITION, Time(1, 1), value
            ),
        ).project_edit_result.status
        is ProjectEditStatus.COMMITTED
    )
    compositing = _compositing(session, clip.id)
    assert compositing.evaluate_transform(Time(1, 1)).position_x == Fraction(30)
    assert compositing.evaluate_transform(Time(1, 1)).position_y == Fraction(-12)


def test_reset_clip_compositing_is_one_atomic_transaction(tmp_path: Path) -> None:
    _, router, session, clip = _stage(tmp_path)
    assert (
        _dispatch(
            router,
            CommandId.EDIT_ADD_CLIP_KEYFRAME,
            AddClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.SCALE, Time(1, 1), Fraction(2)
            ),
        ).project_edit_result.status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _dispatch(
            router,
            CommandId.EDIT_ADD_CLIP_KEYFRAME,
            AddClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.OPACITY, Time(1, 1), Fraction(1, 2)
            ),
        ).project_edit_result.status
        is ProjectEditStatus.COMMITTED
    )
    before = session.observe()
    result = _dispatch(
        router,
        CommandId.EDIT_RESET_CLIP_COMPOSITING,
        ResetClipCompositingCommandPayload(
            clip.id,
            (
                AnimatableParameter.POSITION,
                AnimatableParameter.SCALE,
                AnimatableParameter.ROTATION,
            ),
        ),
    )

    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1
    compositing = _compositing(session, clip.id)
    assert compositing.animation is not None
    assert compositing.animation.scale is None
    assert compositing.animation.opacity is not None
    assert compositing.opacity == Fraction(1)


def test_locked_track_rejects_keyframe_command_without_side_effects(
    tmp_path: Path,
) -> None:
    _, router, session, clip = _stage(tmp_path)
    track_id = next(
        track.id
        for track in session.observe().project.timeline.tracks
        if any(item.id == clip.id for item in track.items)
    )
    assert (
        _dispatch(
            router,
            CommandId.EDIT_SET_TRACK_LOCK,
            SetTrackLockCommandPayload(track_id, True),
        ).status
        is CommandResultStatus.EXECUTED
    )
    before = session.observe()
    result = _dispatch(
        router,
        CommandId.EDIT_ADD_CLIP_KEYFRAME,
        AddClipKeyframeCommandPayload(
            clip.id, AnimatableParameter.OPACITY, Time(1, 1), Fraction(1)
        ),
    )

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.owner_error is not None
    assert result.owner_error.details == (("cause_code", "track_locked"),)
    after = session.observe()
    assert after.state == before.state
    assert after.editing == before.editing


def test_stale_workspace_revision_is_rejected(tmp_path: Path) -> None:
    _, router, session, clip = _stage(tmp_path)
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    router.dispatch(
        WorkspaceCommandInvocation(
            "bump",
            CommandId.EDIT_ADD_CLIP_KEYFRAME,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=AddClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.OPACITY, Time(1, 1), Fraction(1)
            ),
        )
    )
    before = session.observe()
    stale = router.dispatch(
        WorkspaceCommandInvocation(
            "stale-keyframe",
            CommandId.EDIT_ADD_CLIP_KEYFRAME,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=AddClipKeyframeCommandPayload(
                clip.id, AnimatableParameter.OPACITY, Time(2, 1), Fraction(0)
            ),
        )
    )

    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    after = session.observe()
    assert after.state == before.state
    assert after.editing == before.editing


def test_unknown_keyframe_target_is_rejected(tmp_path: Path) -> None:
    _, router, session, clip = _stage(tmp_path)
    before = session.observe()
    missing = _dispatch(
        router,
        CommandId.EDIT_UPDATE_CLIP_KEYFRAME,
        UpdateClipKeyframeCommandPayload(
            clip.id, AnimatableParameter.OPACITY, "missing", Fraction(1)
        ),
    )

    assert missing.status is CommandResultStatus.REJECTED
    after = session.observe()
    assert after.state == before.state


def test_payload_rejects_type_mismatched_keyframe_values(tmp_path: Path) -> None:
    with pytest.raises(TypeError):
        AddClipKeyframeCommandPayload(
            "clip",
            AnimatableParameter.POSITION,
            Time(1, 1),
            Fraction(1),  # type: ignore[arg-type]
        )
    with pytest.raises(TypeError):
        AddClipKeyframeCommandPayload(
            "clip",
            AnimatableParameter.OPACITY,
            Time(1, 1),
            PositionValue(),  # type: ignore[arg-type]
        )
    with pytest.raises(TypeError):
        AddClipKeyframeCommandPayload(
            "clip", AnimatableParameter.OPACITY, 1, Fraction(1)  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        ResetClipCompositingCommandPayload("clip", ())
    with pytest.raises(ValueError):
        ResetClipCompositingCommandPayload(
            "clip",
            (AnimatableParameter.OPACITY, AnimatableParameter.OPACITY),
        )
    with pytest.raises(TypeError):
        SetClipKeyframeInterpolationCommandPayload(
            "clip", AnimatableParameter.OPACITY, "k", "linear"  # type: ignore[arg-type]
        )
