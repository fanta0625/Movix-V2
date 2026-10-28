"""Sequence cover-frame editing through the one unified Project history.

EDL-UC-001: publishing or clearing the Sequence poster is one submission, one
history transaction. An equal value is a no-op and a misaligned or
out-of-program capture is rejected by Core with zero side effects.
"""

from __future__ import annotations

from movix.core import (
    SequenceCoverFrame,
    Time,
    create_cover_content_digest,
)
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    SetSequenceCoverFrameEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.core.test_sequence_cover_frame import _project


def _execute(session, operation, *, name="Sequence cover"):
    observation = session.observe()
    return session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(operation,),
            name=name,
        )
    )


def _cover(project, *, frame: Time | None = None) -> SequenceCoverFrame:
    return SequenceCoverFrame(
        frame=Time(12, 25) if frame is None else frame,
        image_sha256="a" * 64,
        image_width=1920,
        image_height=1080,
        content_digest=create_cover_content_digest(project),
    )


def test_set_and_clear_are_one_transaction_each() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    cover = _cover(before.project)
    result = _execute(session, SetSequenceCoverFrameEdit(cover))
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert after.project.sequence.cover_frame == cover
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
    assert after.state.is_dirty is True

    cleared = _execute(session, SetSequenceCoverFrameEdit(None))
    assert cleared.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.sequence.cover_frame is None

    session.editing.undo(expected=session.observe().editing.version)
    assert session.observe().project.sequence.cover_frame == cover
    session.editing.undo(expected=session.observe().editing.version)
    assert session.observe().project.sequence.cover_frame is None
    session.editing.redo(expected=session.observe().editing.version)
    assert session.observe().project.sequence.cover_frame == cover


def test_equal_cover_value_is_a_no_op() -> None:
    _, session = stage_session(project=_project())
    cover = _cover(session.observe().project)
    _execute(session, SetSequenceCoverFrameEdit(cover))
    baseline = session.observe()
    result = _execute(session, SetSequenceCoverFrameEdit(cover))
    assert result.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.version == baseline.editing.version
    assert session.observe().editing.history.entry_count == (
        baseline.editing.history.entry_count
    )


def test_misaligned_or_out_of_program_capture_is_rejected() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    for frame in (Time(7, 1000), Time.seconds(5)):
        rejected = _execute(
            session,
            SetSequenceCoverFrameEdit(_cover(before.project, frame=frame)),
        )
        assert rejected.status is ProjectEditStatus.REJECTED
        after = session.observe()
        assert after.project.sequence.cover_frame is None
        assert after.editing.version == before.editing.version
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count
        )


def test_cover_never_changes_the_timeline() -> None:
    _, session = stage_session(project=_project())
    before = session.observe().project.timeline
    _execute(session, SetSequenceCoverFrameEdit(_cover(session.observe().project)))
    after = session.observe().project.timeline
    assert after == before
    assert after.duration == before.duration
