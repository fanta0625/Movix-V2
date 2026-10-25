"""Effect timeline range mutations share the ordinary Project transaction."""

import pytest

from movix.core import Time, TimeRange
from movix.editing import (
    AddClipEffectEdit, ProjectEditStatus, SetClipEffectRangeEdit, SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_compositing_edit import _project
from tests.editing.test_clip_effect_edit import _blur, _clip, _execute


def test_range_edit_is_one_transaction_and_undo_restores_whole_clip():
    _, session = stage_session(project=_project())
    _execute(session, AddClipEffectEdit("clip-v1", _blur()))
    before = session.observe()
    rate = session.observe().project.sequence.program_settings.edit_rate
    span = TimeRange(Time.frames(4, rate), Time.frames(12, rate))
    result = _execute(session, SetClipEffectRangeEdit("clip-v1", "effect-blur", span))
    assert result.status is ProjectEditStatus.COMMITTED
    assert _clip(session).effects[0].active_range == span
    assert session.observe().editing.history.entry_count == before.editing.history.entry_count + 1
    session.editing.undo(expected=session.observe().editing.version)
    assert _clip(session).effects[0].active_range is None
    session.editing.redo(expected=session.observe().editing.version)
    assert _clip(session).effects[0].active_range == span
    stable = session.observe()
    _execute(session, SetClipEffectRangeEdit("clip-v1", "effect-blur", span))
    assert session.observe().editing == stable.editing


@pytest.mark.parametrize("start,duration", [(-1, 5), (0, 500)])
def test_range_outside_owner_is_rejected_without_side_effects(start, duration):
    _, session = stage_session(project=_project())
    _execute(session, AddClipEffectEdit("clip-v1", _blur()))
    before = session.observe()
    result = _execute(session, SetClipEffectRangeEdit(
        "clip-v1", "effect-blur", TimeRange(Time(start, 25), Time(duration, 25)),
    ))
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing == before.editing
    assert session.observe().state == before.state


def test_misaligned_effect_range_is_rejected():
    _, session = stage_session(project=_project())
    _execute(session, AddClipEffectEdit("clip-v1", _blur()))
    before = session.observe()
    result = _execute(session, SetClipEffectRangeEdit(
        "clip-v1", "effect-blur", TimeRange(Time(1, 100), Time.seconds(1)),
    ))
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing == before.editing
