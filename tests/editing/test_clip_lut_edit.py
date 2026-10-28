"""Clip creative LUT through the unified editing/history engine.

Owner: ``movix.editing``. Apply, replace, retune, reset and remove are one
explicit submission each: exactly one history entry, a no-op when the value is
unchanged, a locked/stale/audio-only rejection with zero side effects, and a
Save/Reopen round trip (Color Contract §12).
"""

from __future__ import annotations

from fractions import Fraction
from hashlib import sha256

from movix.core import (
    ClipCreativeLut,
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    SetClipLutEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_compositing_edit import (
    _audio_only_project,
    _project,
)


def lut_id(seed: str) -> str:
    return "sha256:" + sha256(seed.encode("utf-8")).hexdigest()


def warm(intensity: Fraction = Fraction(1)) -> ClipCreativeLut:
    return ClipCreativeLut(
        lut_id=lut_id("warm"),
        name="Warm Film",
        size=17,
        intensity=intensity,
    )


def cool(intensity: Fraction = Fraction(1)) -> ClipCreativeLut:
    return ClipCreativeLut(
        lut_id=lut_id("cool"),
        name="Cool Teal",
        size=17,
        intensity=intensity,
    )


def _execute(session, operations, *, expected=None, name="Set Clip LUT"):
    observation = session.observe()
    version = observation.editing.version if expected is None else expected
    return session.editing.execute(
        ProjectEditRequest(
            expected=version,
            operations=tuple(operations),
            name=name,
        )
    )


def _lut(session):
    return session.observe().project.timeline.get_clip("clip-v1").lut


def test_apply_is_one_entry_and_survives_undo_redo() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()

    result = _execute(session, (SetClipLutEdit("clip-v1", warm()),))

    assert result.status is ProjectEditStatus.COMMITTED
    assert result.entry_id is not None
    after = session.observe()
    assert (
        after.editing.version.project_revision
        == before.editing.version.project_revision + 1
    )
    assert (
        after.editing.history.entry_count
        == before.editing.history.entry_count + 1
    )
    assert _lut(session) == warm()
    assert after.state.is_dirty

    undone = session.editing.undo(expected=session.observe().editing.version)
    assert undone.status is ProjectEditStatus.COMMITTED
    assert _lut(session) is None

    redone = session.editing.redo(expected=session.observe().editing.version)
    assert redone.status is ProjectEditStatus.COMMITTED
    assert _lut(session) == warm()


def test_repeated_value_is_a_no_op() -> None:
    _, session = stage_session(project=_project())
    assert _execute(session, (SetClipLutEdit("clip-v1", warm()),)).status is (
        ProjectEditStatus.COMMITTED
    )
    before = session.observe()

    result = _execute(session, (SetClipLutEdit("clip-v1", warm()),))

    assert result.status is ProjectEditStatus.NO_OP
    assert session.observe().editing == before.editing


def test_intensity_replace_and_remove_are_separate_transactions() -> None:
    _, session = stage_session(project=_project())
    assert _execute(session, (SetClipLutEdit("clip-v1", warm()),)).status is (
        ProjectEditStatus.COMMITTED
    )

    assert _execute(
        session, (SetClipLutEdit("clip-v1", warm(Fraction(2, 5))),)
    ).status is ProjectEditStatus.COMMITTED
    assert _lut(session) == warm(Fraction(2, 5))

    assert _execute(session, (SetClipLutEdit("clip-v1", cool()),)).status is (
        ProjectEditStatus.COMMITTED
    )
    assert _lut(session) == cool()

    assert _execute(session, (SetClipLutEdit("clip-v1", None),)).status is (
        ProjectEditStatus.COMMITTED
    )
    assert _lut(session) is None

    for _ in range(4):
        assert session.editing.undo(
            expected=session.observe().editing.version
        ).status is ProjectEditStatus.COMMITTED
    assert _lut(session) is None


def test_locked_track_and_audio_only_targets_are_rejected_without_side_effects() -> None:
    _, session = stage_session(project=_project())
    assert _execute(
        session, (SetTrackLockEdit("track-v1", True),)
    ).status is ProjectEditStatus.COMMITTED
    before = session.observe()

    result = _execute(session, (SetClipLutEdit("clip-v1", warm()),))

    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing == before.editing
    assert _lut(session) is None

    _, audio_session = stage_session(project=_audio_only_project(), suffix="b")
    audio_before = audio_session.observe()

    rejected = _execute(
        audio_session, (SetClipLutEdit("clip-a1", warm()),)
    )

    assert rejected.status is ProjectEditStatus.REJECTED
    assert audio_session.observe().editing == audio_before.editing


def test_stale_revision_is_rejected() -> None:
    _, session = stage_session(project=_project())
    observation = session.observe()
    stale = session.observe()
    session.editing.execute(
        ProjectEditRequest(
            expected=stale.editing.version,
            operations=(SetClipLutEdit("clip-v1", cool()),),
            name="Set Clip LUT",
        )
    )
    current = session.observe()

    result = _execute(
        session,
        (SetClipLutEdit("clip-v1", warm()),),
        expected=observation.editing.version,
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.version == current.editing.version
    assert _lut(session) == cool()


def test_structural_edits_and_save_reopen_keep_the_reference() -> None:
    project, session = stage_session(project=_project())
    assert _execute(session, (SetClipLutEdit("clip-v1", warm()),)).status is (
        ProjectEditStatus.COMMITTED
    )
    context = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/projects/lut.movix.json"
    )
    document = project_to_bytes(
        session.observe().project, target_context=context
    )
    reopened = project_from_bytes(document, source_context=context)

    assert reopened.timeline.get_clip("clip-v1").lut == warm()

    # Move the Clip and split it: the reference follows the content.
    accepted = session.observe().project
    editor = accepted.edit_timeline(accepted.timeline.id)
    editor.shift_clip("clip-v1", Time.seconds(1))
    assert accepted.timeline.get_clip("clip-v1").lut == warm()
    editor.split_clip(
        "clip-v1",
        Time.seconds(4),
        new_clip_id="clip-v1-right",
        new_element_ids=("clip-v1-right-element",),
    )
    assert accepted.timeline.get_clip("clip-v1").lut == warm()
    assert accepted.timeline.get_clip("clip-v1-right").lut == warm()
