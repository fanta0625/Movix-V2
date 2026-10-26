"""Clip-owned audio fade through the unified editing/history engine.

Owner: ``movix.editing``. The fade is one Clip-owned value written by its own
operation: one transaction, no clamping, a structured refusal for a value that
cannot fit the visible Clip, locked/stale zero side effects, Undo/Redo and
Save/Reopen parity with the other Clip-owned static values.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    ClipAudioFade,
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    DeleteClipEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    SetClipAudioFadeEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_compositing_edit import _audio_only_project


def _execute(session, operation, *, expected=None, name="Set Clip Audio Fade"):
    observation = session.observe()
    version = observation.editing.version if expected is None else expected
    return session.editing.execute(
        ProjectEditRequest(
            expected=version,
            operations=(operation,),
            name=name,
        )
    )


def _clip(session):
    return session.observe().project.timeline.get_clip("clip-a1")


def _fade(in_value, out_value) -> ClipAudioFade:
    return ClipAudioFade(
        fade_in=Time.seconds(in_value), fade_out=Time.seconds(out_value)
    )


def test_set_audio_fade_is_one_undoable_transaction() -> None:
    _, session = stage_session(project=_audio_only_project())
    before = session.observe()
    fade = _fade(Fraction(1, 2), Fraction(3, 4))
    result = _execute(session, SetClipAudioFadeEdit("clip-a1", fade))
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert _clip(session).audio_fade == fade
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
    assert after.editing.version.project_revision == (
        before.editing.version.project_revision + 1
    )
    assert after.state.is_dirty

    session.editing.undo(expected=session.observe().editing.version)
    assert _clip(session).audio_fade is None
    session.editing.redo(expected=session.observe().editing.version)
    assert _clip(session).audio_fade == fade


def test_same_audio_fade_is_a_no_op() -> None:
    _, session = stage_session(project=_audio_only_project())
    fade = _fade(1, 0)
    assert _execute(
        session, SetClipAudioFadeEdit("clip-a1", fade)
    ).status is ProjectEditStatus.COMMITTED
    before = session.observe()
    result = _execute(session, SetClipAudioFadeEdit("clip-a1", fade))
    assert result.status is ProjectEditStatus.NO_OP
    after = session.observe()
    assert after.editing == before.editing
    assert after.state == before.state


def test_clearing_the_audio_fade_is_one_transaction() -> None:
    _, session = stage_session(project=_audio_only_project())
    assert _execute(
        session, SetClipAudioFadeEdit("clip-a1", _fade(1, 1))
    ).status is ProjectEditStatus.COMMITTED
    before = session.observe()
    assert _execute(
        session, SetClipAudioFadeEdit("clip-a1", None)
    ).status is ProjectEditStatus.COMMITTED
    assert _clip(session).audio_fade is None
    after = session.observe()
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )


def test_over_long_audio_fade_is_refused_without_side_effects() -> None:
    _, session = stage_session(project=_audio_only_project())
    before = session.observe()
    result = _execute(
        session,
        SetClipAudioFadeEdit("clip-a1", _fade(Fraction(3, 2), Fraction(1))),
    )
    # The Clip is 2 s long; 1.5 s + 1 s cannot fit and is refused, not clamped.
    assert result.status is not ProjectEditStatus.COMMITTED
    after = session.observe()
    assert _clip(session).audio_fade is None
    assert after.editing == before.editing
    assert after.state == before.state


def test_locked_track_refuses_the_audio_fade() -> None:
    _, session = stage_session(project=_audio_only_project())
    assert _execute(
        session, SetTrackLockEdit("track-a1", True)
    ).status is ProjectEditStatus.COMMITTED
    before = session.observe()
    result = _execute(
        session, SetClipAudioFadeEdit("clip-a1", _fade(1, 0))
    )
    assert result.status is not ProjectEditStatus.COMMITTED
    after = session.observe()
    assert after.editing == before.editing
    assert after.state == before.state
    assert _clip(session).audio_fade is None


def test_stale_audio_fade_request_has_zero_side_effects() -> None:
    _, session = stage_session(project=_audio_only_project())
    stale = session.observe().editing.version
    assert _execute(
        session, SetClipAudioFadeEdit("clip-a1", _fade(1, 1))
    ).status is ProjectEditStatus.COMMITTED
    before = session.observe()
    result = _execute(
        session,
        SetClipAudioFadeEdit("clip-a1", _fade(Fraction(1, 2), 0)),
        expected=stale,
    )
    assert result.status is not ProjectEditStatus.COMMITTED
    assert session.observe().editing == before.editing
    assert session.observe().state == before.state


def test_audio_fade_survives_save_reopen_and_undo_of_delete() -> None:
    project = _audio_only_project()
    _, session = stage_session(project=project)
    fade = _fade(Fraction(1, 4), Fraction(5, 4))
    assert _execute(
        session, SetClipAudioFadeEdit("clip-a1", fade)
    ).status is ProjectEditStatus.COMMITTED
    from movix.core._timeline_codec import timeline_document

    stored = {"timeline": timeline_document(session.observe().project.timeline)}
    clip_items = stored["timeline"]["tracks"][0]["items"]
    assert clip_items[0]["audio_fade"] == {
        "fade_in": {"value": 1, "timescale": 4},
        "fade_out": {"value": 5, "timescale": 4},
    }
    context = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/media/audio.wav"
    )
    reopened = project_from_bytes(
        project_to_bytes(session.observe().project, target_context=context),
        source_context=context,
    )
    assert reopened.timeline.get_clip("clip-a1").audio_fade == fade

    # Deleting the Clip removes its fade; Undo restores both together.
    assert _execute(
        session,
        DeleteClipEdit("clip-a1"),
        name="Delete Clip",
    ).status is ProjectEditStatus.COMMITTED
    assert all(
        clip.id != "clip-a1"
        for track in session.observe().project.timeline.tracks
        for clip in track.items
    )
    session.editing.undo(expected=session.observe().editing.version)
    assert _clip(session).audio_fade == fade
