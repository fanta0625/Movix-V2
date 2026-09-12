"""Native Project editing tests for the atomic ``SplitClipEdit``.

These tests cover ``TE-REQ-058`` / ``TE-SC-009`` at the editing owner: one
``SplitClipEdit`` expands to a linked pair through the same transaction, keeps
the left side's identity, produces exactly one history entry, and rejects
boundary, gap, empty or frame-misaligned targets without any mutation.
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
    target_project_from_v04_bytes,
    target_project_to_v04_bytes,
)
from movix.editing import (
    ProjectEditingErrorCode,
    ProjectEditRequest,
    ProjectEditStatus,
    SetTrackLockEdit,
    SplitClipEdit,
)
from tests.app.test_track_add_remove import stage_session


def _make_project(*, linked: bool) -> Project:
    project = Project.create(
        name="Split Edit",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Split media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/split.mov",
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
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    source_range = TimeRange(Time.seconds(2), Time.seconds(2))
    if linked:
        editor.insert_linked_av_clips(
            video_track_id="track-v1",
            audio_track_id="track-a1",
            asset_id="asset-1",
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.seconds(2),
            asset_source_range=source_range,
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
            source_range=source_range,
            clip_id="clip-v1",
        )
    return project


def _execute(session, operation):
    observation = session.observe()
    return session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(operation,),
            name="Split clip",
        )
    )


def test_split_edit_partitions_one_clip_into_a_single_transaction() -> None:
    _, session = stage_session(project=_make_project(linked=False))
    result = _execute(session, SplitClipEdit("clip-v1", Time.seconds(3)))

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    left = timeline.get_item("clip-v1")
    right = next(
        item
        for item in timeline.get_track("track-v1").items
        if item.id != "clip-v1"
    )
    # The left side keeps the original identity and source start.
    assert left.timeline_range == TimeRange(Time.seconds(2), Time.seconds(1))
    assert left.source_range == TimeRange(Time.seconds(2), Time.seconds(1))
    # The right side opens at the exact split time and keeps mapping.
    assert right.timeline_range == TimeRange(Time.seconds(3), Time.seconds(1))
    assert right.source_range == TimeRange(Time.seconds(3), Time.seconds(1))
    assert result.observation.history.entry_count == 1
    assert result.observation.history.cursor == 1


def test_split_edit_right_identity_is_stable_across_undo_and_redo() -> None:
    _, session = stage_session(project=_make_project(linked=False))
    committed = _execute(session, SplitClipEdit("clip-v1", Time.seconds(3)))
    right_id = next(
        item.id
        for item in session.observe().project.timeline.get_track("track-v1").items
        if item.id != "clip-v1"
    )

    undone = session.editing.undo(expected=committed.observation.version)
    assert undone is not None
    assert session.observe().editing.history.cursor == 0
    assert session.observe().editing.history.entry_count == 1
    assert len(session.observe().project.timeline.get_track("track-v1").items) == 1

    redone = session.editing.redo(expected=session.observe().editing.version)
    assert redone is not None
    timeline = session.observe().project.timeline
    assert timeline.get_item(right_id).timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(1))
    )
    assert len(timeline.get_track("track-v1").items) == 2


def test_split_edit_expands_linked_pair_once_and_keeps_both_sides_linked() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    result = _execute(session, SplitClipEdit("clip-v1", Time.seconds(3)))

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    left_video = timeline.get_item("clip-v1")
    left_audio = timeline.get_item("clip-a1")
    # The left pair keeps its original identity and link. The stream
    # presentation offset shifts the source start one second behind the
    # Timeline start.
    assert left_video.timeline_range == TimeRange(Time.seconds(2), Time.seconds(1))
    assert left_video.source_range == TimeRange(Time.seconds(1), Time.seconds(1))
    assert left_audio.timeline_range == left_video.timeline_range
    assert left_audio.source_range == left_video.source_range
    left_link = timeline.find_av_clip_link_for_clip("clip-v1")
    assert left_link is not None and left_link.id == "link-1"

    # Exactly one new composite card exists and both members are linked.
    right_video = next(
        item
        for item in timeline.get_track("track-v1").items
        if item.id not in {"clip-v1"}
    )
    right_link = timeline.find_av_clip_link_for_clip(right_video.id)
    assert right_link is not None
    assert right_link.id != left_link.id
    right_audio = timeline.get_item(right_link.audio_clip_id)
    assert right_video.timeline_range == right_audio.timeline_range
    assert right_video.timeline_range == TimeRange(Time.seconds(3), Time.seconds(1))
    assert right_video.source_range == TimeRange(Time.seconds(2), Time.seconds(1))
    assert right_audio.source_range == right_video.source_range
    assert len(timeline.av_clip_links) == 2
    assert result.observation.history.entry_count == 1


def test_split_edit_addresses_linked_pair_from_the_audio_member() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    result = _execute(session, SplitClipEdit("clip-a1", Time.seconds(3)))

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    # The audio member expands to the whole linked pair and never splits alone.
    assert timeline.get_item("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(1))
    )
    assert timeline.get_item("clip-a1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(1))
    )
    assert len(timeline.av_clip_links) == 2
    assert result.observation.history.entry_count == 1


@pytest.mark.parametrize(
    "at",
    (
        Time.seconds(2),  # left edge
        Time.seconds(4),  # right edge
        Time.seconds(1),  # gap before the Clip
        Time.seconds(6),  # gap / Sequence EOS after the Clip
    ),
)
def test_split_edit_rejects_edges_and_gaps_without_mutation(at: Time) -> None:
    _, session = stage_session(project=_make_project(linked=False))
    before = session.observe()

    result = _execute(session, SplitClipEdit("clip-v1", at))

    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.editing.history.entry_count == 0
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty is False
    assert after.project.timeline.get_track("track-v1").items == (
        before.project.timeline.get_track("track-v1").items
    )


def test_split_edit_rejects_non_frame_aligned_source_mapping_atomically() -> None:
    _, session = stage_session(project=_make_project(linked=False))
    before = session.observe()

    # 101/33 s lands strictly inside the Clip but is not a legal edit or source
    # frame boundary, so the split side cannot be proven.
    result = _execute(session, SplitClipEdit("clip-v1", Time(101, 33)))

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.FRAME_MISALIGNED.value
    after = session.observe()
    assert after.editing.history.entry_count == 0
    assert after.state.project_revision == before.state.project_revision
    assert after.project.timeline.get_track("track-v1").items == (
        before.project.timeline.get_track("track-v1").items
    )


def test_split_edit_rejects_locked_video_track_atomically() -> None:
    _, session = stage_session(project=_make_project(linked=False))
    locked = _execute(session, SetTrackLockEdit("track-v1", True))
    assert locked.status is ProjectEditStatus.COMMITTED
    before = session.observe()

    result = _execute(session, SplitClipEdit("clip-v1", Time.seconds(3)))

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.project_revision == before.state.project_revision
    assert after.project.timeline.get_track("track-v1").items == (
        before.project.timeline.get_track("track-v1").items
    )


def test_split_edit_rejects_locked_linked_companion_atomically() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    locked = _execute(session, SetTrackLockEdit("track-a1", True))
    assert locked.status is ProjectEditStatus.COMMITTED
    before = session.observe()

    result = _execute(session, SplitClipEdit("clip-v1", Time.seconds(3)))

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.project.timeline.get_item("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(2))
    )
    assert after.project.timeline.get_item("clip-a1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(2))
    )
    assert len(after.project.timeline.av_clip_links) == 1


def test_split_edit_rejects_a_stale_expected_version() -> None:
    _, session = stage_session(project=_make_project(linked=False))
    observation = session.observe()
    locked = _execute(session, SetTrackLockEdit("track-v1", True))
    assert locked.status is ProjectEditStatus.COMMITTED

    rejected = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(SplitClipEdit("clip-v1", Time.seconds(3)),),
            name="Split clip",
        )
    )

    assert rejected.status is ProjectEditStatus.REJECTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(2))
    )
    assert len(timeline.get_track("track-v1").items) == 1


def test_split_edit_save_reopen_round_trip_keeps_left_identity_and_link() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    result = _execute(session, SplitClipEdit("clip-v1", Time.seconds(3)))
    assert result.status is ProjectEditStatus.COMMITTED
    right_link = next(
        link
        for link in session.observe().project.timeline.av_clip_links
        if link.id != "link-1"
    )

    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/split.movix")
    reopened = target_project_from_v04_bytes(
        target_project_to_v04_bytes(
            session.observe().project,
            target_context=context,
        ),
        source_context=context,
    )
    timeline = reopened.timeline
    assert timeline.get_item("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(1))
    )
    assert timeline.get_item("clip-a1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(1))
    )
    assert timeline.find_av_clip_link_for_clip("clip-v1").id == "link-1"
    assert timeline.get_item(right_link.video_clip_id).timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(1))
    )
    assert timeline.get_item(right_link.audio_clip_id).timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(1))
    )
    assert len(timeline.av_clip_links) == 2
