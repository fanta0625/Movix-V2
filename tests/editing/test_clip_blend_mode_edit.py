"""Clip blend mode through the unified editing/history engine.

Owner: ``movix.editing``. Blend mode is a Clip-owned fixed value written by its
own operation, so it shares the single history engine with Transform/Opacity and
must survive structural edits, Undo/Redo and Save/Reopen exactly
(Effects Contract §5/§3.4).
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    Clip,
    ClipBlendMode,
    ClipCompositing,
    ClipTransform,
    ConformPolicy,
    ProjectDocumentContext,
    MediaPathFlavor,
    Time,
    TimeRange,
    TrackKind,
    VideoElement,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    DeleteClipEdit,
    ProjectEditingErrorCode,
    SetClipBlendModeEdit,
    SetClipOpacityEdit,
    SetClipTransformEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.editing.test_clip_compositing_edit import (
    _audio_only_project,
    _compositing,
    _project,
)


def _execute(session, operations, *, expected=None, name="Set Clip Blend Mode"):
    observation = session.observe()
    version = observation.editing.version if expected is None else expected
    return session.editing.execute(
        ProjectEditRequest(
            expected=version,
            operations=tuple(operations),
            name=name,
        )
    )


def _blend(session, mode: ClipBlendMode = ClipBlendMode.MULTIPLY) -> None:
    result = _execute(session, (SetClipBlendModeEdit("clip-v1", mode),))
    assert result.status is ProjectEditStatus.COMMITTED


def test_set_blend_mode_commits_one_entry_and_keeps_other_fields() -> None:
    _, session = stage_session(project=_project())
    transform = ClipTransform(position_x=Fraction(7, 2), scale=Fraction(2))
    assert _execute(
        session,
        (
            SetClipTransformEdit("clip-v1", transform),
            SetClipOpacityEdit("clip-v1", Fraction(1, 3)),
        ),
    ).status is ProjectEditStatus.COMMITTED
    before = session.observe()
    result = _execute(
        session, (SetClipBlendModeEdit("clip-v1", ClipBlendMode.OVERLAY),)
    )

    assert result.status is ProjectEditStatus.COMMITTED
    assert result.entry_id is not None
    after = session.observe()
    compositing = _compositing(session)
    assert compositing.blend_mode is ClipBlendMode.OVERLAY
    assert compositing.opacity == Fraction(1, 3)
    assert compositing.transform == transform
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1
    assert after.editing.version.project_revision == (
        before.editing.version.project_revision + 1
    )
    assert after.state.is_dirty


@pytest.mark.parametrize("mode", tuple(ClipBlendMode))
def test_repeating_the_current_mode_is_unchanged(mode: ClipBlendMode) -> None:
    _, session = stage_session(project=_project())
    if mode is not ClipBlendMode.NORMAL:
        _blend(session, mode)
    before = session.observe()
    result = _execute(session, (SetClipBlendModeEdit("clip-v1", mode),))

    assert result.status is ProjectEditStatus.NO_OP
    after = session.observe()
    assert after.editing == before.editing
    assert after.state == before.state


def test_reset_to_normal_is_one_undoable_edit() -> None:
    _, session = stage_session(project=_project())
    _blend(session, ClipBlendMode.SCREEN)
    committed = session.observe()
    result = _execute(session, (SetClipBlendModeEdit("clip-v1", ClipBlendMode.NORMAL),))

    assert result.status is ProjectEditStatus.COMMITTED
    assert _compositing(session).blend_mode is ClipBlendMode.NORMAL
    assert session.observe().editing.history.entry_count == (
        committed.editing.history.entry_count + 1
    )

    session.editing.undo(expected=session.observe().editing.version)
    assert _compositing(session).blend_mode is ClipBlendMode.SCREEN
    session.editing.redo(expected=session.observe().editing.version)
    assert _compositing(session).blend_mode is ClipBlendMode.NORMAL


def test_locked_and_stale_targets_have_zero_side_effects() -> None:
    _, session = stage_session(project=_project())
    stale_version = session.observe().editing.version
    _blend(session, ClipBlendMode.MULTIPLY)

    stale = _execute(
        session,
        (SetClipBlendModeEdit("clip-v1", ClipBlendMode.OVERLAY),),
        expected=stale_version,
    )
    assert stale.status is ProjectEditStatus.REJECTED
    assert stale.error is not None
    assert stale.error.code in {
        ProjectEditingErrorCode.PROJECT_STALE,
        ProjectEditingErrorCode.TARGET_STALE,
    }

    locked = _execute(
        session, (SetTrackLockEdit("track-v1", True),)
    )
    assert locked.status is ProjectEditStatus.COMMITTED
    locked_observation = session.observe()
    rejected = _execute(
        session, (SetClipBlendModeEdit("clip-v1", ClipBlendMode.OVERLAY),)
    )
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.TRACK_LOCKED

    after = session.observe()
    assert _compositing(session).blend_mode is ClipBlendMode.MULTIPLY
    assert (
        after.editing.history.entry_count
        == locked_observation.editing.history.entry_count
    )
    assert after.editing.version == locked_observation.editing.version


def test_audio_only_target_is_rejected_without_side_effects() -> None:
    _, session = stage_session(project=_audio_only_project())
    before = session.observe()
    result = _execute(session, (SetClipBlendModeEdit("clip-a1", ClipBlendMode.SCREEN),))

    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.editing == before.editing
    assert after.state == before.state


def test_blend_mode_survives_save_reopen() -> None:
    _, session = stage_session(project=_project())
    _blend(session, ClipBlendMode.OVERLAY)
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/blend.movix")
    reopened = project_from_bytes(
        project_to_bytes(session.observe().project, target_context=context),
        source_context=context,
    )
    compositing = reopened.timeline.get_clip("clip-v1").compositing
    assert compositing is not None
    assert compositing.blend_mode is ClipBlendMode.OVERLAY


def _structural_project() -> object:
    from movix.core import (
        AudioStream,
        ContainerStreamBinding,
        FrameRate,
        LocalSemanticMediaTarget,
        ProgramCanvas,
        ProgramSettings,
        Project,
        StreamKind,
        VideoStream,
    )

    project = Project.create(
        name="Blend structural",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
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
                frame_rate=FrameRate(30, 1),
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
    for clip_id, start in (
        ("clip-a", 0),
        ("clip-b", 2),
        ("clip-c", 4),
    ):
        element = VideoElement(
            f"{clip_id}-element",
            "asset-1",
            "video-0",
            TimeRange(Time.seconds(start), Time.seconds(2)),
            TimeRange(Time.zero(), Time.seconds(2)),
            ConformPolicy.NONE,
        )
        editor.insert_clip(
            "track-v1",
            Clip(
                clip_id,
                clip_id,
                TimeRange(Time.seconds(start), Time.seconds(2)),
                (element,),
                primary_element_id=element.id,
                compositing=ClipCompositing(
                    blend_mode=ClipBlendMode.MULTIPLY,
                ),
            ),
        )
    return project


def _clip_blend(project, clip_id: str) -> ClipBlendMode:
    clip = project.timeline.get_clip(clip_id)
    assert clip.compositing is not None
    return clip.compositing.blend_mode


def test_move_and_trim_keep_blend_mode() -> None:
    project = _structural_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.move_clip("clip-c", target_track_id="track-v1", at=Time.seconds(8))
    assert _clip_blend(project, "clip-c") is ClipBlendMode.MULTIPLY
    editor.trim_clip_end("clip-a", Time.seconds(Fraction(3, 2)))
    assert _clip_blend(project, "clip-a") is ClipBlendMode.MULTIPLY
    editor.trim_clip_start("clip-a", Time.seconds(Fraction(1, 30)))
    assert _clip_blend(project, "clip-a") is ClipBlendMode.MULTIPLY


def test_slip_ripple_roll_and_slide_keep_blend_mode() -> None:
    project = _structural_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.slip_clip("clip-a", Time.seconds(Fraction(1, 2)))
    assert _clip_blend(project, "clip-a") is ClipBlendMode.MULTIPLY

    editor.ripple_trim_clip_end("clip-a", Time.seconds(Fraction(3, 2)))
    assert _clip_blend(project, "clip-a") is ClipBlendMode.MULTIPLY
    assert _clip_blend(project, "clip-b") is ClipBlendMode.MULTIPLY

    editor.roll_trim("clip-a", Time.seconds(Fraction(5, 3)))
    assert _clip_blend(project, "clip-a") is ClipBlendMode.MULTIPLY
    assert _clip_blend(project, "clip-b") is ClipBlendMode.MULTIPLY

    editor.slide_clip("clip-b", Time.seconds(Fraction(1, 30)))
    assert _clip_blend(project, "clip-b") is ClipBlendMode.MULTIPLY
    assert _clip_blend(project, "clip-a") is ClipBlendMode.MULTIPLY
    assert _clip_blend(project, "clip-c") is ClipBlendMode.MULTIPLY


def test_delete_clip_and_undo_restore_blend_mode() -> None:
    _, session = stage_session(project=_project())
    _blend(session, ClipBlendMode.OVERLAY)

    deleted = _execute(session, (DeleteClipEdit("clip-v1"),))
    assert deleted.status is ProjectEditStatus.COMMITTED
    assert all(
        clip.id != "clip-v1"
        for track in session.observe().project.timeline.tracks
        for clip in track.items
    )

    session.editing.undo(expected=session.observe().editing.version)
    assert _compositing(session).blend_mode is ClipBlendMode.OVERLAY


def test_split_creates_two_independent_clips_with_the_same_blend() -> None:
    project = _structural_project()
    editor = project.edit_timeline(project.timeline.id)
    left, right = editor.split_clip(
        "clip-b",
        Time.seconds(3),
        new_clip_id="clip-b-right",
        new_element_ids=("clip-b-right-element",),
    )
    assert left.compositing is not None and right.compositing is not None
    assert left.compositing.blend_mode is ClipBlendMode.MULTIPLY
    assert right.compositing.blend_mode is ClipBlendMode.MULTIPLY
    editor.trim_clip_end("clip-b-right", Time.seconds(Fraction(7, 2)))
    assert _clip_blend(project, "clip-b") is ClipBlendMode.MULTIPLY
    assert _clip_blend(project, "clip-b-right") is ClipBlendMode.MULTIPLY
