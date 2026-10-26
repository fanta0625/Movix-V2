"""Clip horizontal mirror through the unified editing/history engine.

Owner: ``movix.editing``. The mirror flag is a Clip-owned closed geometry switch
inside :class:`ClipTransform`; its own operation must produce exactly one history
entry, no-op on a repeated toggle, reject locked/stale/audio-only targets with
zero side effects, and survive structural edits, Undo/Redo and Save/Reopen
(Effects Contract §3.1/§3.4/§5).
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    ClipTransform,
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    DeleteClipEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    ProjectEditingErrorCode,
    SetClipMirrorEdit,
    SetClipOpacityEdit,
    SetClipTransformEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_blend_mode_edit import _structural_project
from tests.editing.test_clip_compositing_edit import (
    _audio_only_project,
    _compositing,
    _project,
)


def _execute(session, operations, *, expected=None, name="Set Clip Mirror"):
    observation = session.observe()
    version = observation.editing.version if expected is None else expected
    return session.editing.execute(
        ProjectEditRequest(
            expected=version,
            operations=tuple(operations),
            name=name,
        )
    )


def _mirror(session) -> bool:
    compositing = _compositing(session)
    return compositing.transform.mirror_horizontal


def test_toggle_is_one_entry_and_keeps_every_other_field() -> None:
    _, session = stage_session(project=_project())
    transform = ClipTransform(
        position_x=Fraction(7, 2),
        position_y=Fraction(-1, 3),
        scale=Fraction(2),
        rotation_degrees_cw=Fraction(30),
    )
    assert _execute(
        session,
        (
            SetClipTransformEdit("clip-v1", transform),
            SetClipOpacityEdit("clip-v1", Fraction(1, 3)),
        ),
    ).status is ProjectEditStatus.COMMITTED
    before = session.observe()

    result = _execute(session, (SetClipMirrorEdit("clip-v1", True),))

    assert result.status is ProjectEditStatus.COMMITTED
    assert result.entry_id is not None
    after = session.observe()
    compositing = _compositing(session)
    assert compositing.transform.mirror_horizontal is True
    assert compositing.transform.position_x == transform.position_x
    assert compositing.transform.position_y == transform.position_y
    assert compositing.transform.scale == transform.scale
    assert compositing.transform.rotation_degrees_cw == transform.rotation_degrees_cw
    assert compositing.opacity == Fraction(1, 3)
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1
    assert after.editing.version.project_revision == (
        before.editing.version.project_revision + 1
    )
    assert after.state.is_dirty


def test_repeating_the_current_mirror_state_is_unchanged() -> None:
    _, session = stage_session(project=_project())
    _execute(session, (SetClipMirrorEdit("clip-v1", True),))
    before = session.observe()

    assert _execute(session, (SetClipMirrorEdit("clip-v1", True),)).status is (
        ProjectEditStatus.NO_OP
    )
    after = session.observe()
    assert after.editing == before.editing
    assert after.state == before.state


def test_toggling_back_restores_the_picture_and_is_undoable() -> None:
    _, session = stage_session(project=_project())
    assert _mirror(session) is False
    original = _compositing(session).transform

    _execute(session, (SetClipMirrorEdit("clip-v1", True),))
    toggled = session.observe()
    assert _execute(session, (SetClipMirrorEdit("clip-v1", False),)).status is (
        ProjectEditStatus.COMMITTED
    )
    assert _compositing(session).transform == original
    assert session.observe().editing.history.entry_count == (
        toggled.editing.history.entry_count + 1
    )

    session.editing.undo(expected=session.observe().editing.version)
    assert _mirror(session) is True
    session.editing.redo(expected=session.observe().editing.version)
    assert _mirror(session) is False


def test_locked_and_stale_targets_have_zero_side_effects() -> None:
    _, session = stage_session(project=_project())
    stale_version = session.observe().editing.version
    _execute(session, (SetClipMirrorEdit("clip-v1", True),))

    stale = _execute(
        session, (SetClipMirrorEdit("clip-v1", False),), expected=stale_version
    )
    assert stale.status is ProjectEditStatus.REJECTED
    assert stale.error is not None
    assert stale.error.code in {
        ProjectEditingErrorCode.PROJECT_STALE,
        ProjectEditingErrorCode.TARGET_STALE,
    }

    assert _execute(session, (SetTrackLockEdit("track-v1", True),)).status is (
        ProjectEditStatus.COMMITTED
    )
    locked_observation = session.observe()
    rejected = _execute(session, (SetClipMirrorEdit("clip-v1", False),))
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.TRACK_LOCKED

    after = session.observe()
    assert _mirror(session) is True
    assert after.editing == locked_observation.editing
    assert after.state == locked_observation.state


def test_audio_only_target_is_rejected_without_side_effects() -> None:
    _, session = stage_session(project=_audio_only_project())
    before = session.observe()

    result = _execute(session, (SetClipMirrorEdit("clip-a1", True),))

    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.editing == before.editing
    assert after.state == before.state


def test_mirror_survives_save_reopen() -> None:
    _, session = stage_session(project=_project())
    _execute(session, (SetClipMirrorEdit("clip-v1", True),))
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/mirror.movix")

    reopened = project_from_bytes(
        project_to_bytes(session.observe().project, target_context=context),
        source_context=context,
    )

    compositing = reopened.timeline.get_clip("clip-v1").compositing
    assert compositing is not None
    assert compositing.transform.mirror_horizontal is True


def test_mirror_survives_move_trim_slip_ripple_roll_and_slide() -> None:
    _, session = stage_session(project=_structural_project())
    _execute(session, (SetClipMirrorEdit("clip-a", True),))
    _execute(session, (SetClipMirrorEdit("clip-b", True),))
    project = session.observe().project
    editor = project.edit_timeline(project.timeline.id)

    def mirrored(clip_id: str) -> bool:
        compositing = project.timeline.get_clip(clip_id).compositing
        assert compositing is not None
        return compositing.transform.mirror_horizontal

    editor.slip_clip("clip-a", Time.seconds(Fraction(1, 2)))
    editor.ripple_trim_clip_end("clip-a", Time.seconds(Fraction(3, 2)))
    editor.roll_trim("clip-a", Time.seconds(Fraction(5, 3)))
    editor.slide_clip("clip-b", Time.seconds(Fraction(1, 30)))
    editor.move_clip("clip-c", target_track_id="track-v1", at=Time.seconds(8))
    editor.trim_clip_end("clip-a", Time.seconds(Fraction(3, 2)))
    editor.trim_clip_start("clip-a", Time.seconds(Fraction(1, 30)))

    assert mirrored("clip-a") is True
    assert mirrored("clip-b") is True
    assert mirrored("clip-c") is False


def test_split_copies_the_mirror_to_both_sides() -> None:
    _, session = stage_session(project=_structural_project())
    _execute(session, (SetClipMirrorEdit("clip-b", True),))
    project = session.observe().project
    editor = project.edit_timeline(project.timeline.id)

    left, right = editor.split_clip(
        "clip-b",
        Time.seconds(3),
        new_clip_id="clip-b-right",
        new_element_ids=("clip-b-right-element",),
    )

    assert left.compositing is not None and right.compositing is not None
    assert left.compositing.transform.mirror_horizontal is True
    assert right.compositing.transform.mirror_horizontal is True
    assert (
        project.timeline.get_clip("clip-b-right").compositing.transform
        .mirror_horizontal
        is True
    )


def test_delete_and_undo_restore_the_mirror() -> None:
    _, session = stage_session(project=_project())
    _execute(session, (SetClipMirrorEdit("clip-v1", True),))

    assert _execute(session, (DeleteClipEdit("clip-v1"),)).status is (
        ProjectEditStatus.COMMITTED
    )
    assert all(
        clip.id != "clip-v1"
        for track in session.observe().project.timeline.tracks
        for clip in track.items
    )

    session.editing.undo(expected=session.observe().editing.version)
    assert _mirror(session) is True
