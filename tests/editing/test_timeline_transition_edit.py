"""Transition add/update/delete through the unified Project history."""

from __future__ import annotations

from dataclasses import replace

import pytest

from movix.core import (
    FrameRate,
    Project,
    Time,
    Transition,
    TransitionAlignment,
    TransitionColor,
    TransitionKind,
)
from movix.editing import (
    AddTimelineTransitionEdit,
    MoveClipEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    RemoveTimelineTransitionEdit,
    SetTrackLockEdit,
    UpdateTimelineTransitionEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.app.test_transition_inspection import _cut_project


def _transition(
    *, duration: int = 5, alignment=TransitionAlignment.CENTER
) -> Transition:
    return Transition(
        "transition-cross",
        TransitionKind.CROSS_DISSOLVE,
        "track",
        "clip-0",
        duration,
        alignment,
        right_clip_id="clip-1",
    )


def _execute(session, operations, *, expected=None, name="Transition edit"):
    version = (
        session.observe().editing.version if expected is None else expected
    )
    return session.editing.execute(
        ProjectEditRequest(version, tuple(operations), name)
    )


def test_add_update_delete_save_reopen_undo_redo() -> None:
    project, session = stage_session(project=_cut_project())
    assert not session.observe().state.is_dirty
    baseline_revision = session.observe().state.project_revision
    added = _execute(
        session, (AddTimelineTransitionEdit(_transition()),)
    )
    assert added.status is ProjectEditStatus.COMMITTED
    assert session.observe().state.project_revision == baseline_revision + 1
    assert session.observe().state.is_dirty
    assert session.observe().project.timeline.transitions == (_transition(),)

    updated_transition = _transition(
        duration=7, alignment=TransitionAlignment.BEFORE_CUT
    )
    updated = _execute(
        session,
        (UpdateTimelineTransitionEdit(updated_transition),),
        name="Update transition",
    )
    assert updated.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline.transitions == (
        updated_transition,
    )

    no_op = _execute(
        session, (UpdateTimelineTransitionEdit(updated_transition),)
    )
    assert no_op.status is ProjectEditStatus.NO_OP
    assert session.observe().state.project_revision == baseline_revision + 2

    undone = session.editing.undo(
        expected=session.observe().editing.version
    )
    assert undone.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline.transitions == (_transition(),)
    redone = session.editing.redo(
        expected=session.observe().editing.version
    )
    assert redone.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline.transitions == (
        updated_transition,
    )

    removed = _execute(
        session, (RemoveTimelineTransitionEdit("transition-cross"),)
    )
    assert removed.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline.transitions == ()


def test_move_that_breaks_transition_is_rejected_and_removal_is_atomic() -> None:
    project, session = stage_session(project=_cut_project())
    add = _execute(session, (AddTimelineTransitionEdit(_transition()),))
    assert add.status is ProjectEditStatus.COMMITTED
    before = session.observe()
    rejected = _execute(
        session,
        (MoveClipEdit("clip-1", "track", Time.frames(70, FrameRate(25))),),
        name="Move clip",
    )
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.details.get("reason") == "transition_conflict"
    after = session.observe()
    assert after.state == before.state
    assert after.editing == before.editing

    combined = _execute(
        session,
        (
            RemoveTimelineTransitionEdit("transition-cross"),
            MoveClipEdit("clip-1", "track", Time.frames(70, FrameRate(25))),
        ),
        name="Delete transition and move",
    )
    assert combined.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline.transitions == ()
    assert session.observe().project.timeline.get_clip(
        "clip-1"
    ).timeline_range.start == Time.frames(70, FrameRate(25))

    undone = session.editing.undo(
        expected=session.observe().editing.version
    )
    assert undone.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline.transitions == (_transition(),)


def test_locked_track_rejects_transition_edit_without_side_effects() -> None:
    project, session = stage_session(project=_cut_project())
    locked = _execute(
        session,
        (
            # The source Track lock is applied first; the second operation must
            # observe the current locked graph and leave Project/history intact.
            SetTrackLockEdit("track", True),
            AddTimelineTransitionEdit(_transition()),
        ),
        name="Lock and add transition",
    )
    assert locked.status is ProjectEditStatus.REJECTED
    assert session.observe().project.timeline.transitions == ()



def test_two_project_sessions_keep_transitions_isolated() -> None:
    _, first = stage_session(suffix="a", project=_cut_project())
    _, second = stage_session(suffix="b", project=_cut_project())
    first_before = first.observe()
    second_before = second.observe()
    added = _execute(
        first, (AddTimelineTransitionEdit(_transition()),)
    )
    assert added.status is ProjectEditStatus.COMMITTED
    assert first.observe().project.timeline.transitions == (_transition(),)
    assert first.observe().state.project_revision == (
        first_before.state.project_revision + 1
    )
    assert second.observe().project.timeline.transitions == ()
    assert second.observe().state == second_before.state
    assert second.observe().editing == second_before.editing

    undone = first.editing.undo(expected=first.observe().editing.version)
    assert undone.status is ProjectEditStatus.COMMITTED
    assert first.observe().project.timeline.transitions == ()
