"""Constant speed and freeze-frame editing through the unified history engine.

Owner: ``movix.editing``. Each operation must produce exactly one history entry,
no-op on a repeated value, reject locked/stale/invalid targets with zero side
effects, and survive Undo/Redo and Save/Reopen (Timeline ``TE-UC-001``/``TE-UC-002``).
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
    TimeRange,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    CreateFreezeFrameEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    SetClipSpeedEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_compositing_edit import _EDIT_RATE, _project


def _frames(count: int) -> Time:
    return Time.frames(count, _EDIT_RATE)


def _execute(session, operations, *, name="Edit"):
    version = session.observe().editing.version
    return session.editing.execute(
        ProjectEditRequest(
            expected=version,
            operations=tuple(operations),
            name=name,
        )
    )


def _clip(session, clip_id: str = "clip-v1"):
    return session.observe().project.timeline.get_clip(clip_id)


def test_speed_is_one_history_entry_and_round_trips() -> None:
    _, session = stage_session(project=_project())
    before = _clip(session)

    result = _execute(
        session, (SetClipSpeedEdit("clip-v1", Fraction(2)),), name="Speed 2x"
    )

    assert result.status is ProjectEditStatus.COMMITTED
    edited = _clip(session)
    assert edited.speed == 2
    assert edited.timeline_range.duration == _frames(30)
    assert edited.elements[0].source_range == before.elements[0].source_range
    assert session.observe().editing.history.entry_count == 1

    undo = session.editing.undo(expected=session.observe().editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    assert _clip(session).time_map is None
    assert _clip(session).timeline_range == before.timeline_range

    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    assert _clip(session).speed == 2


def test_speed_is_a_noop_when_unchanged() -> None:
    _, session = stage_session(project=_project())
    _execute(session, (SetClipSpeedEdit("clip-v1", Fraction(2)),))

    result = _execute(session, (SetClipSpeedEdit("clip-v1", Fraction(2)),))

    assert result.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.history.entry_count == 1


def test_speed_rejects_locked_and_stale_with_zero_side_effects() -> None:
    _, session = stage_session(project=_project())
    _execute(session, (SetTrackLockEdit("track-v1", True),))
    before = session.observe()

    result = _execute(session, (SetClipSpeedEdit("clip-v1", Fraction(2)),))

    assert result.status is not ProjectEditStatus.COMMITTED
    observation = session.observe()
    assert observation.editing == before.editing
    assert observation.state == before.state

    _, fresh = stage_session(project=_project())
    stale_version = fresh.observe().editing.version
    _execute(fresh, (SetClipSpeedEdit("clip-v1", Fraction(2)),))
    result = fresh.editing.execute(
        ProjectEditRequest(
            expected=stale_version,
            operations=(SetClipSpeedEdit("clip-v1", Fraction(3)),),
            name="Stale speed",
        )
    )
    assert result.status is not ProjectEditStatus.COMMITTED
    assert _clip(fresh).speed == 2


def test_speed_rejects_an_out_of_range_value() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()

    result = _execute(session, (SetClipSpeedEdit("clip-v1", Fraction(100)),))

    assert result.status is not ProjectEditStatus.COMMITTED
    assert session.observe().editing == before.editing


def test_freeze_is_one_entry_with_ripple_and_undo() -> None:
    _, session = stage_session(project=_project())
    before = _clip(session)

    result = _execute(
        session,
        (
            CreateFreezeFrameEdit(
                clip_id="clip-v1",
                at=Time.seconds(3),
                duration=_frames(25),
                new_clip_id="clip-freeze",
                new_element_id="element-freeze",
                right_clip_id="clip-right",
                new_right_element_ids=("element-right",),
            ),
        ),
        name="Freeze frame",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    track = session.observe().project.timeline.get_track("track-v1")
    assert tuple(item.id for item in track.items) == (
        "clip-v1",
        "clip-freeze",
        "clip-right",
    )
    freeze = _clip(session, "clip-freeze")
    assert freeze.is_freeze
    assert freeze.timeline_range == TimeRange(Time.seconds(3), _frames(25))
    assert freeze.elements[0].source_range.duration == _EDIT_RATE.frame_duration
    assert session.observe().editing.history.entry_count == 1
    # The source Clip's tail keeps its exact source mapping.
    right = _clip(session, "clip-right")
    assert right.elements[0].source_range == TimeRange(
        before.elements[0].source_range.start + Time.seconds(1),
        Time.seconds(1),
    )

    session.editing.undo(expected=session.observe().editing.version)
    assert tuple(
        item.id for item in session.observe().project.timeline.get_track("track-v1").items
    ) == ("clip-v1",)
    assert _clip(session).timeline_range == before.timeline_range

    session.editing.redo(expected=session.observe().editing.version)
    assert _clip(session, "clip-freeze").is_freeze


def test_freeze_rejects_a_misaligned_duration() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()

    result = _execute(
        session,
        (
            CreateFreezeFrameEdit(
                clip_id="clip-v1",
                at=Time.seconds(3),
                duration=Time.seconds(Fraction(1, 7)),
                new_clip_id="clip-freeze",
                new_element_id="element-freeze",
                right_clip_id="clip-right",
                new_right_element_ids=("element-right",),
            ),
        ),
    )

    assert result.status is not ProjectEditStatus.COMMITTED
    observation = session.observe()
    assert observation.editing == before.editing
    assert observation.state == before.state


def test_speed_and_freeze_survive_save_reopen() -> None:
    _, session = stage_session(project=_project())
    _execute(session, (SetClipSpeedEdit("clip-v1", Fraction(3, 2)),))
    _execute(
        session,
        (
            CreateFreezeFrameEdit(
                clip_id="clip-v1",
                at=Time.seconds(3),
                duration=_frames(10),
                new_clip_id="clip-freeze",
                new_element_id="element-freeze",
                right_clip_id="clip-right",
                new_right_element_ids=("element-right",),
            ),
        ),
    )
    context = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/edit/project.movix"
    )
    payload = project_to_bytes(session.observe().project, target_context=context)

    reopened = project_from_bytes(payload, source_context=context)
    reopened.validate()

    assert reopened.timeline.get_clip("clip-v1").speed == Fraction(3, 2)
    freeze = reopened.timeline.get_clip("clip-freeze")
    assert freeze.is_freeze
    assert freeze.elements[0].source_range.duration == _EDIT_RATE.frame_duration
    assert reopened.timeline.get_clip("clip-right").speed == Fraction(3, 2)
