"""Clip Transform / Opacity editing through the shared history engine.

Owner: ``movix.editing``. These tests drive the real app ``ProjectSession``
(``tests.app.test_track_add_remove.stage_session``) so the assertions cover the
single history entry, one revision advance, dirty/saved baseline, stale and
locked zero-side-effect policy required by the Effects/Compositing Contract §5.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    Clip,
    ClipBlendMode,
    ClipCompositing,
    ClipTransform,
    ContainerStreamBinding,
    ElementKind,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    ProjectEditingErrorCode,
    SetClipBlendModeEdit,
    SetClipOpacityEdit,
    SetClipTransformEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session

_EDIT_RATE = FrameRate(30, 1)


def _project() -> Project:
    project = Project.create(
        name="Compositing Edit",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Compositing media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/compositing.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                frame_rate=_EDIT_RATE,
                presentation_offset=Time.seconds(1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                presentation_offset=Time.seconds(1),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    source_range = TimeRange(Time.seconds(3), Time.seconds(2))
    components = [
        PlacementComponent(
            "clip-v1-element",
            "asset-1",
            "video-0",
            ElementKind.VIDEO,
            source_range,
            presentation_offset=Time.seconds(1),
            stream_duration=Time.seconds(10),
        )
    ]
    clip = assemble_clip(
        clip_id="clip-v1",
        name="clip-v1",
        at=Time.seconds(2),
        components=tuple(components),
    )
    editor.insert_clip("track-v1", clip)
    return project


def _audio_only_project() -> Project:
    project = Project.create(
        name="Audio only",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Audio media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/audio.wav",
        ),
        streams=(
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                presentation_offset=Time.seconds(1),
            ),
        ),
        confirmed_stream_ids=("audio-0",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    clip = assemble_clip(
        clip_id="clip-a1",
        name="clip-a1",
        at=Time.seconds(2),
        components=(
            PlacementComponent(
                "clip-a1-element",
                "asset-1",
                "audio-0",
                ElementKind.AUDIO,
                TimeRange(Time.seconds(3), Time.seconds(2)),
                presentation_offset=Time.seconds(1),
                stream_duration=Time.seconds(10),
            ),
        ),
    )
    editor.insert_clip("track-a1", clip)
    return project


def _execute(session, operation, *, expected=None, name="Set Clip Compositing"):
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
    clip: Clip = session.observe().project.timeline.get_clip("clip-v1")
    assert clip.compositing is not None
    return clip.compositing


def test_set_transform_commits_one_entry_and_one_revision() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    transform = ClipTransform(
        position_x=Fraction(-3, 2),
        position_y=Fraction(5, 4),
        scale=Fraction(3, 2),
        rotation_degrees_cw=Fraction(45, 2),
    )
    result = _execute(session, SetClipTransformEdit("clip-v1", transform))

    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert _compositing(session).transform == transform
    assert _compositing(session).opacity == Fraction(1)
    assert _compositing(session).blend_mode is ClipBlendMode.NORMAL
    assert after.editing.history.entry_count == 1
    assert after.editing.history.cursor == 1
    assert (
        after.editing.version.project_revision
        == before.editing.version.project_revision + 1
    )
    assert after.state.is_dirty
    assert result.entry_id is not None


def test_set_opacity_commits_and_keeps_transform_and_blend() -> None:
    _, session = stage_session(project=_project())
    transform = ClipTransform(position_x=Fraction(7, 2), scale=Fraction(2))
    assert (
        _execute(session, SetClipTransformEdit("clip-v1", transform))
    ).status is ProjectEditStatus.COMMITTED
    assert (
        _execute(
            session,
            SetClipBlendModeEdit("clip-v1", ClipBlendMode.MULTIPLY),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    result = _execute(
        session,
        SetClipOpacityEdit("clip-v1", Fraction(1, 3)),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    compositing = _compositing(session)
    assert compositing.transform == transform
    assert compositing.opacity == Fraction(1, 3)
    assert compositing.blend_mode is ClipBlendMode.MULTIPLY


@pytest.mark.parametrize(
    "operation",
    [
        SetClipTransformEdit("clip-v1", ClipTransform()),
        SetClipOpacityEdit("clip-v1", Fraction(1)),
    ],
)
def test_identity_submission_is_no_op_unchanged(operation) -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    result = _execute(session, operation)

    assert result.status is ProjectEditStatus.NO_OP
    after = session.observe()
    assert after.editing.history.entry_count == 0
    assert after.editing.history.cursor == 0
    assert after.editing.version == before.editing.version
    assert after.state.is_dirty is False
    assert after.project.timeline.get_clip("clip-v1").compositing == (
        before.project.timeline.get_clip("clip-v1").compositing
    )


def test_invalid_drafts_are_rejected_before_touching_history() -> None:
    with pytest.raises(TypeError):
        SetClipTransformEdit("clip-v1", object())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SetClipOpacityEdit("clip-v1", 1.0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        SetClipOpacityEdit("clip-v1", True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SetClipOpacityEdit("clip-v1", Fraction(3, 2))
    with pytest.raises(ValueError):
        SetClipOpacityEdit("clip-v1", Fraction(-1, 2))
    with pytest.raises(TypeError):
        SetClipBlendModeEdit("clip-v1", "multiply")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SetClipTransformEdit("", ClipTransform())
    with pytest.raises(TypeError):
        SetClipTransformEdit(3, ClipTransform())  # type: ignore[arg-type]


def test_non_video_target_is_rejected_without_side_effects() -> None:
    _, session = stage_session(project=_audio_only_project())
    before = session.observe()
    result = _execute(session, SetClipTransformEdit("clip-a1", ClipTransform()))

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == "invalid_clip"
    assert result.error.details.get("reason") == "clip_has_no_video_element"
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history.entry_count == 0
    assert after.state.is_dirty is False


def test_locked_track_rejects_without_side_effects() -> None:
    _, session = stage_session(project=_project())
    assert (
        _execute(session, SetTrackLockEdit("track-v1", True)).status
        is ProjectEditStatus.COMMITTED
    )
    before = session.observe()
    result = _execute(
        session,
        SetClipTransformEdit("clip-v1", ClipTransform(scale=Fraction(2))),
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    after = session.observe()
    assert after.project.timeline.get_clip("clip-v1").compositing == (
        before.project.timeline.get_clip("clip-v1").compositing
    )
    assert after.editing.version == before.editing.version
    assert after.editing.history.cursor == before.editing.history.cursor
    assert after.state.is_dirty == before.state.is_dirty


@pytest.mark.parametrize(
    "stale_operation",
    [
        SetClipTransformEdit("clip-v1", ClipTransform(scale=Fraction(2))),
        SetClipOpacityEdit("clip-v1", Fraction(1, 2)),
    ],
)
def test_stale_revision_is_rejected_without_side_effects(stale_operation) -> None:
    _, session = stage_session(project=_project())
    stale_version = session.observe().editing.version
    assert (
        _execute(session, SetClipTransformEdit("clip-v1", ClipTransform()))
        .status
        is ProjectEditStatus.NO_OP
    )
    assert (
        _execute(
            session,
            SetClipTransformEdit(
                "clip-v1", ClipTransform(rotation_degrees_cw=Fraction(90))
            ),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    before = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=stale_version,
            operations=(stale_operation,),
            name="Stale clip compositing",
        )
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code in {
        ProjectEditingErrorCode.PROJECT_STALE,
        ProjectEditingErrorCode.TARGET_STALE,
    }
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history.entry_count == before.editing.history.entry_count
    assert _compositing(session).transform == ClipTransform(
        rotation_degrees_cw=Fraction(90)
    )


def test_undo_redo_restore_transform_and_opacity_exactly() -> None:
    _, session = stage_session(project=_project())
    transform = ClipTransform(
        position_x=Fraction(3),
        position_y=Fraction(-2),
        scale=Fraction(4, 3),
        rotation_degrees_cw=Fraction(30),
    )
    assert (
        _execute(session, SetClipTransformEdit("clip-v1", transform)).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _execute(
            session,
            SetClipOpacityEdit("clip-v1", Fraction(1, 4)),
        ).status
        is ProjectEditStatus.COMMITTED
    )
    after_changes = session.observe()
    assert after_changes.state.is_dirty
    assert after_changes.editing.history.entry_count == 2

    first_undo = session.editing.undo(expected=session.observe().editing.version)
    assert first_undo.status is ProjectEditStatus.COMMITTED
    assert _compositing(session).transform == transform
    assert _compositing(session).opacity == Fraction(1)

    second_undo = session.editing.undo(expected=session.observe().editing.version)
    assert second_undo.status is ProjectEditStatus.COMMITTED
    assert _compositing(session).transform == ClipTransform()
    assert _compositing(session).opacity == Fraction(1)
    # Back at the saved baseline: clean again.
    assert session.observe().state.is_dirty is False
    assert session.observe().editing.history.entry_count == 2

    first_redo = session.editing.redo(expected=session.observe().editing.version)
    assert first_redo.status is ProjectEditStatus.COMMITTED
    assert _compositing(session).transform == transform
    assert _compositing(session).opacity == Fraction(1)
    assert session.observe().state.is_dirty

    second_redo = session.editing.redo(expected=session.observe().editing.version)
    assert second_redo.status is ProjectEditStatus.COMMITTED
    assert _compositing(session).transform == transform
    assert _compositing(session).opacity == Fraction(1, 4)


def test_compositing_survives_save_reopen() -> None:
    _, session = stage_session(project=_project())
    transform = ClipTransform(
        position_x=Fraction(-7, 2),
        scale=Fraction(5, 4),
        rotation_degrees_cw=Fraction(270),
    )
    assert (
        _execute(session, SetClipTransformEdit("clip-v1", transform)).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        _execute(session, SetClipOpacityEdit("clip-v1", Fraction(2, 5))).status
        is ProjectEditStatus.COMMITTED
    )

    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/compositing.movix")
    reopened = project_from_bytes(
        project_to_bytes(session.observe().project, target_context=context),
        source_context=context,
    )
    compositing = reopened.timeline.get_clip("clip-v1").compositing
    assert compositing is not None
    assert compositing.transform == transform
    assert compositing.opacity == Fraction(2, 5)
    assert compositing.blend_mode is ClipBlendMode.NORMAL
