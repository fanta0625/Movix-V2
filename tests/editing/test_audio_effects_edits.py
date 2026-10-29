"""One-transaction Element effects and Program limiter edits on unified history.

Owner: ``movix.editing``. Both values are written by their own operation: one
transaction, one Undo step, a structured refusal for a locked track or a stale
revision with zero side effects, and Save/Reopen parity with the other static
Clip-owned and Sequence-owned values.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from movix.core import (
    AudioCompressor,
    AudioElementEffects,
    AudioElementMix,
    AudioEqBand,
    AudioEqualizer,
    AudioLimiter,
    CoreError,
    ErrorCode,
    ProjectDocumentContext,
    MediaPathFlavor,
    Time,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    SetAudioElementEffectsEdit,
    SetAudioElementMixEdit,
    SetProgramAudioLimiterEdit,
    SetTrackAudioLevelEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_compositing_edit import _audio_only_project


def _execute(session, operation, *, expected=None, name="Audio edit"):
    observation = session.observe()
    version = observation.editing.version if expected is None else expected
    return session.editing.execute(
        ProjectEditRequest(
            expected=version,
            operations=(operation,),
            name=name,
        )
    )


def _undo(session):
    return session.editing.undo(expected=session.observe().editing.version)


def _redo(session):
    return session.editing.redo(expected=session.observe().editing.version)


def _clip(session):
    return session.observe().project.timeline.get_clip("clip-a1")


def _effects() -> AudioElementEffects:
    return AudioElementEffects(
        equalizer=AudioEqualizer(
            peaking=AudioEqBand(Fraction(1_000), Fraction(6), Fraction(1))
        ),
        compressor=AudioCompressor(threshold_db=Fraction(-18)),
    )


def test_effects_edit_is_one_transaction_and_keeps_level_and_channels() -> None:
    _, session = stage_session(project=_audio_only_project())
    element = _clip(session).elements[0]
    _execute(
        session,
        SetAudioElementMixEdit(
            "clip-a1", element.id, AudioElementMix(Fraction(-6), (1, 0))
        ),
    )
    _execute(session, SetTrackAudioLevelEdit("track-a1", Fraction(-3)))
    revision = session.observe().editing.version.project_revision

    result = _execute(
        session, SetAudioElementEffectsEdit("clip-a1", element.id, _effects())
    )
    assert result.status is ProjectEditStatus.COMMITTED
    updated = _clip(session).elements[0]
    assert updated.mix.effects == _effects()
    assert updated.mix.level_db == Fraction(-6)
    assert updated.mix.channels == (1, 0)
    assert (
        session.observe().project.timeline.get_track("track-a1").audio_level_db
        == Fraction(-3)
    )
    assert (
        session.observe().editing.version.project_revision == revision + 1
    )

    # The same value is a no-op: no new revision, no new history entry.
    _execute(
        session, SetAudioElementEffectsEdit("clip-a1", element.id, _effects())
    )
    assert (
        session.observe().editing.version.project_revision == revision + 1
    )

    _undo(session)
    assert _clip(session).elements[0].mix.effects is None
    assert _clip(session).elements[0].mix.level_db == Fraction(-6)
    _redo(session)
    assert _clip(session).elements[0].mix.effects == _effects()


def test_effects_edit_on_a_locked_track_has_zero_side_effects() -> None:
    _, session = stage_session(project=_audio_only_project())
    element = _clip(session).elements[0]
    _execute(session, SetTrackLockEdit("track-a1", True))
    before = session.observe()
    result = _execute(
        session,
        SetAudioElementEffectsEdit("clip-a1", element.id, _effects()),
    )
    assert result.status is not ProjectEditStatus.COMMITTED
    after = session.observe()
    assert after.editing == before.editing
    assert after.state == before.state
    assert _clip(session).elements[0].mix == element.mix


def test_program_limiter_edit_keeps_the_other_program_settings() -> None:
    _, session = stage_session(project=_audio_only_project())
    settings = session.observe().project.sequence.program_settings
    limiter = AudioLimiter(Fraction(-1, 2), Fraction(80), True)
    result = _execute(session, SetProgramAudioLimiterEdit(limiter))
    assert result.status is ProjectEditStatus.COMMITTED
    updated = session.observe().project.sequence.program_settings
    assert updated.audio_limiter == limiter
    assert updated.edit_rate == settings.edit_rate
    assert updated.canvas == settings.canvas
    assert updated.color_intent == settings.color_intent
    _undo(session)
    assert (
        session.observe().project.sequence.program_settings.audio_limiter
        == AudioLimiter()
    )


def test_limiter_and_effects_survive_a_save_and_reopen(tmp_path) -> None:
    _, session = stage_session(project=_audio_only_project())
    element = _clip(session).elements[0]
    limiter = AudioLimiter(Fraction(-3), Fraction(120), True)
    _execute(
        session,
        SetAudioElementEffectsEdit("clip-a1", element.id, _effects()),
        name="Set audio effects",
    )
    _execute(
        session,
        SetProgramAudioLimiterEdit(limiter),
        name="Set program audio limiter",
    )
    context = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/project/Edit.movix"
    )
    payload = project_to_bytes(
        session.observe().project, target_context=context
    )
    reopened = project_from_bytes(payload, source_context=context)
    assert reopened.sequence.program_settings.audio_limiter == limiter
    assert reopened.timeline.get_clip("clip-a1").elements[0].mix.effects == _effects()


def test_bypass_is_a_persistent_auditable_value() -> None:
    _, session = stage_session(project=_audio_only_project())
    element = _clip(session).elements[0]
    bypassed = AudioElementEffects(
        equalizer=replace(_effects().equalizer, enabled=False)
    )
    _execute(
        session, SetAudioElementEffectsEdit("clip-a1", element.id, bypassed)
    )
    stored = _clip(session).elements[0].mix.effects
    assert stored is not None
    assert stored.equalizer is not None
    assert stored.equalizer.enabled is False
    assert stored.is_identity is True
