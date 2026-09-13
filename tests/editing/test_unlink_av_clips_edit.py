"""Native Project editing tests for the atomic ``UnlinkAVClipsEdit``.

These tests cover ``TE-REQ-049A`` / ``TE-SC-003`` at the editing owner: one
``UnlinkAVClipsEdit`` deletes only the exact ``AVClipLink``, keeps both member
Clips value-for-value, produces exactly one history entry, restores the same
link identity through Undo and rejects locked, missing, non-linked or stale
targets without any mutation.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    ErrorCode,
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
    create_project_semantic_snapshot,
    target_project_from_v04_bytes,
    target_project_to_v04_bytes,
)
from movix.editing import (
    ProjectEditingErrorCode,
    ProjectEditRequest,
    ProjectEditStatus,
    SetTrackLockEdit,
    UnlinkAVClipsEdit,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from tests.app.test_track_add_remove import stage_session


def _make_project(
    *, linked: bool = True, locked_audio: bool = False
) -> Project:
    project = Project.create(
        name="Unlink Edit",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Unlink media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/unlink.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    if locked_audio:
        editor.set_track_lock("track-a1", True)
    if linked:
        editor.insert_linked_av_clips(
            video_track_id="track-v1",
            audio_track_id="track-a1",
            asset_id="asset-1",
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.seconds(2),
            asset_source_range=TimeRange(Time.seconds(1), Time.seconds(4)),
            video_clip_id="clip-v1",
            audio_clip_id="clip-a1",
            link_id="link-1",
        )
    else:
        editor.insert_media_clip(
            track_id="track-v1",
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.seconds(2),
            source_range=TimeRange(Time.seconds(1), Time.seconds(4)),
            clip_id="clip-v1",
        )
        editor.insert_media_clip(
            track_id="track-a1",
            asset_id="asset-1",
            stream_id="audio-0",
            at=Time.seconds(2),
            source_range=TimeRange(Time.seconds(1), Time.seconds(4)),
            clip_id="clip-a1",
        )
    return project


def _execute(session, operation):
    observation = session.observe()
    return session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(operation,),
            name="Unlink audio and video",
        )
    )


def _program(project: Project) -> ProgramEvaluationSuccess:
    result = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            session_id="unlink-edit-test",
            project_id=project.id,
            sequence_id=project.sequence.id,
            graph_id=project.timeline.id,
            project_revision=0,
            project_snapshot=create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def test_unlink_removes_only_the_link_and_keeps_members() -> None:
    _, session = stage_session(project=_make_project())
    before = session.observe().project.timeline
    before_video = before.get_item("clip-v1")
    before_audio = before.get_item("clip-a1")
    before_link = before.get_av_clip_link("link-1")

    result = _execute(session, UnlinkAVClipsEdit("clip-v1"))

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.av_clip_links == ()
    assert timeline.tracks == before.tracks
    assert timeline.get_item("clip-v1") == before_video
    assert timeline.get_item("clip-a1") == before_audio
    assert before_link.video_clip_id == "clip-v1"
    assert before_link.audio_clip_id == "clip-a1"
    assert result.observation.history.entry_count == 1
    assert result.observation.history.cursor == 1
    assert session.observe().state.is_dirty is True


def test_unlink_can_be_addressed_through_the_audio_member() -> None:
    _, session = stage_session(project=_make_project())
    result = _execute(session, UnlinkAVClipsEdit("clip-a1"))

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.av_clip_links == ()
    assert timeline.get_item("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(4))
    )
    assert timeline.get_item("clip-a1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(4))
    )
    assert result.observation.history.entry_count == 1


def test_unlink_undo_restores_exact_link_identity_and_redo() -> None:
    _, session = stage_session(project=_make_project())
    original_link = session.observe().project.timeline.get_av_clip_link(
        "link-1"
    )
    committed = _execute(session, UnlinkAVClipsEdit("clip-v1"))
    assert committed.status is ProjectEditStatus.COMMITTED

    undone = session.editing.undo(expected=committed.observation.version)

    assert undone is not None
    timeline = session.observe().project.timeline
    assert timeline.av_clip_links == (original_link,)
    assert timeline.find_av_clip_link_for_clip("clip-v1") == original_link
    assert session.observe().editing.history.cursor == 0

    redone = session.editing.redo(expected=session.observe().editing.version)

    assert redone is not None
    assert session.observe().project.timeline.av_clip_links == ()
    assert session.observe().editing.history.cursor == 1


def test_unlink_rejects_a_non_linked_target_without_history() -> None:
    _, session = stage_session(project=_make_project(linked=False))
    before = session.observe()

    result = _execute(session, UnlinkAVClipsEdit("clip-v1"))

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.INVALID_AV_LINK.value
    after = session.observe()
    assert after.editing.history.entry_count == 0
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty is False
    assert after.project.timeline == before.project.timeline


def test_unlink_rejects_a_locked_companion_atomically() -> None:
    _, session = stage_session(project=_make_project(locked_audio=True))
    before = session.observe()

    result = _execute(session, UnlinkAVClipsEdit("clip-v1"))

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    after = session.observe()
    assert after.editing.history.entry_count == 0
    assert after.state.project_revision == before.state.project_revision
    assert after.project.timeline.av_clip_links == (
        before.project.timeline.av_clip_links
    )
    assert after.project.timeline.tracks == before.project.timeline.tracks


def test_unlink_rejects_a_locked_video_track_atomically() -> None:
    _, session = stage_session(project=_make_project())
    locked = _execute(session, SetTrackLockEdit("track-v1", True))
    assert locked.status is ProjectEditStatus.COMMITTED
    before = session.observe()

    result = _execute(session, UnlinkAVClipsEdit("clip-v1"))

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.project_revision == before.state.project_revision
    assert after.project.timeline.av_clip_links == (
        before.project.timeline.av_clip_links
    )
    assert after.project.timeline.tracks == before.project.timeline.tracks


def test_unlink_rejects_a_stale_expected_version() -> None:
    _, session = stage_session(project=_make_project())
    observation = session.observe()
    locked = _execute(session, SetTrackLockEdit("track-v1", True))
    assert locked.status is ProjectEditStatus.COMMITTED

    rejected = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(UnlinkAVClipsEdit("clip-v1"),),
            name="Unlink audio and video",
        )
    )

    assert rejected.status is ProjectEditStatus.REJECTED
    timeline = session.observe().project.timeline
    assert len(timeline.av_clip_links) == 1


def test_unlink_keeps_program_audio_and_video_contributions_equal() -> None:
    _, session = stage_session(project=_make_project())
    before_program = _program(session.observe().project)

    result = _execute(session, UnlinkAVClipsEdit("clip-v1"))
    assert result.status is ProjectEditStatus.COMMITTED
    after_program = _program(session.observe().project)

    assert after_program.semantics == before_program.semantics
    assert after_program.capability_requirements == (
        before_program.capability_requirements
    )
    assert after_program.source_dependencies == (
        before_program.source_dependencies
    )


def test_unlink_save_reopen_round_trip_keeps_both_clips() -> None:
    _, session = stage_session(project=_make_project())
    result = _execute(session, UnlinkAVClipsEdit("clip-v1"))
    assert result.status is ProjectEditStatus.COMMITTED

    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/unlink.movix")
    reopened = target_project_from_v04_bytes(
        target_project_to_v04_bytes(
            session.observe().project,
            target_context=context,
        ),
        source_context=context,
    )
    timeline = reopened.timeline
    assert timeline.av_clip_links == ()
    assert timeline.get_item("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(4))
    )
    assert timeline.get_item("clip-a1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(4))
    )


@pytest.mark.parametrize("clip_id", ("clip-v1", "clip-a1"))
def test_unlink_edit_opens_from_either_member_only_once(clip_id: str) -> None:
    _, session = stage_session(project=_make_project())
    result = _execute(session, UnlinkAVClipsEdit(clip_id))

    assert result.status is ProjectEditStatus.COMMITTED
    assert session.observe().editing.history.entry_count == 1
