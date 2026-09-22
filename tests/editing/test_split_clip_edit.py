"""Native Project editing tests for the atomic ``SplitClipEdit``.

Migrated to the sole composite ``Clip -> Element`` model: one ``SplitClipEdit``
partitions exactly one Clip container (and therefore every Element inside it)
through the same transaction, keeps the left side's identity, produces exactly
one history entry, and rejects boundary, gap, empty or frame-misaligned targets
without any mutation.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    ElementKind,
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
)
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    ProjectEditingErrorCode,
    ProjectEditRequest,
    ProjectEditStatus,
    SetTrackLockEdit,
    SplitClipEdit,
)
from tests.app.test_track_add_remove import stage_session

_VIDEO_ELEMENT = "clip-v1-element"
_AUDIO_ELEMENT = "clip-a1-element"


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
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    source_range = TimeRange(Time.seconds(2), Time.seconds(2))
    components = [
        PlacementComponent(
            _VIDEO_ELEMENT,
            "asset-1",
            "video-0",
            ElementKind.VIDEO,
            source_range,
            presentation_offset=Time.seconds(1),
            stream_duration=Time.seconds(10),
        )
    ]
    if linked:
        components.append(
            PlacementComponent(
                _AUDIO_ELEMENT,
                "asset-1",
                "audio-0",
                ElementKind.AUDIO,
                source_range,
                presentation_offset=Time.seconds(1),
                stream_duration=Time.seconds(10),
            )
        )
    clip = assemble_clip(
        clip_id="clip-v1",
        name="clip-v1",
        at=Time.seconds(2),
        components=tuple(components),
    )
    editor.insert_clip("track-v1", clip)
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
    result = _execute(
        session,
        SplitClipEdit(
            "clip-v1", Time.seconds(3), "clip-v1-right", (_VIDEO_ELEMENT + "-r",)
        ),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    left = timeline.get_clip("clip-v1")
    right = timeline.get_clip("clip-v1-right")
    # The left side keeps the original identity and source start.
    assert left.timeline_range == TimeRange(Time.seconds(2), Time.seconds(1))
    assert left.elements[0].source_range == TimeRange(
        Time.seconds(1), Time.seconds(1)
    )
    # The right side opens at the exact split time and keeps mapping.
    assert right.timeline_range == TimeRange(Time.seconds(3), Time.seconds(1))
    assert right.elements[0].source_range == TimeRange(
        Time.seconds(2), Time.seconds(1)
    )
    assert result.observation.history.entry_count == 1
    assert result.observation.history.cursor == 1


def test_split_edit_right_identity_is_stable_across_undo_and_redo() -> None:
    _, session = stage_session(project=_make_project(linked=False))
    committed = _execute(
        session,
        SplitClipEdit(
            "clip-v1", Time.seconds(3), "clip-v1-right", (_VIDEO_ELEMENT + "-r",)
        ),
    )

    undone = session.editing.undo(expected=committed.observation.version)
    assert undone is not None
    assert session.observe().editing.history.cursor == 0
    assert session.observe().editing.history.entry_count == 1
    assert len(session.observe().project.timeline.get_track("track-v1").items) == 1

    redone = session.editing.redo(expected=session.observe().editing.version)
    assert redone is not None
    timeline = session.observe().project.timeline
    assert timeline.get_clip("clip-v1-right").timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(1))
    )
    assert len(timeline.get_track("track-v1").items) == 2


def test_split_edit_partitions_every_element_of_the_container() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    result = _execute(
        session,
        SplitClipEdit(
            "clip-v1",
            Time.seconds(3),
            "clip-v1-right",
            (_VIDEO_ELEMENT + "-r", _AUDIO_ELEMENT + "-r"),
        ),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    left = timeline.get_clip("clip-v1")
    right = timeline.get_clip("clip-v1-right")
    assert left.timeline_range == TimeRange(Time.seconds(2), Time.seconds(1))
    assert [element.id for element in left.elements] == [
        _VIDEO_ELEMENT,
        _AUDIO_ELEMENT,
    ]
    assert [element.source_range for element in left.elements] == [
        TimeRange(Time.seconds(1), Time.seconds(1)),
        TimeRange(Time.seconds(1), Time.seconds(1)),
    ]
    assert right.timeline_range == TimeRange(Time.seconds(3), Time.seconds(1))
    assert [element.id for element in right.elements] == [
        _VIDEO_ELEMENT + "-r",
        _AUDIO_ELEMENT + "-r",
    ]
    assert [element.source_range for element in right.elements] == [
        TimeRange(Time.seconds(2), Time.seconds(1)),
        TimeRange(Time.seconds(2), Time.seconds(1)),
    ]
    assert len(timeline.get_track("track-v1").items) == 2
    assert len(timeline.get_track("track-a1").items) == 0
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

    result = _execute(
        session,
        SplitClipEdit(
            "clip-v1", at, "clip-v1-right", (_VIDEO_ELEMENT + "-r",)
        ),
    )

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
    result = _execute(
        session,
        SplitClipEdit(
            "clip-v1", Time(101, 33), "clip-v1-right", (_VIDEO_ELEMENT + "-r",)
        ),
    )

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


def test_split_edit_rejects_locked_owner_track_atomically() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    locked = _execute(session, SetTrackLockEdit("track-v1", True))
    assert locked.status is ProjectEditStatus.COMMITTED
    before = session.observe()

    result = _execute(
        session,
        SplitClipEdit(
            "clip-v1",
            Time.seconds(3),
            "clip-v1-right",
            (_VIDEO_ELEMENT + "-r", _AUDIO_ELEMENT + "-r"),
        ),
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.project_revision == before.state.project_revision
    clip = after.project.timeline.get_clip("clip-v1")
    assert clip.timeline_range == TimeRange(Time.seconds(2), Time.seconds(2))
    assert [element.id for element in clip.elements] == [
        _VIDEO_ELEMENT,
        _AUDIO_ELEMENT,
    ]


def test_split_edit_ignores_an_unrelated_locked_track() -> None:
    _, session = stage_session(project=_make_project(linked=False))
    locked = _execute(session, SetTrackLockEdit("track-a1", True))
    assert locked.status is ProjectEditStatus.COMMITTED

    result = _execute(
        session,
        SplitClipEdit(
            "clip-v1", Time.seconds(3), "clip-v1-right", (_VIDEO_ELEMENT + "-r",)
        ),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip("clip-v1-right").timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(1))
    )
    assert timeline.get_track("track-a1").items == ()


def test_split_edit_rejects_a_stale_expected_version() -> None:
    _, session = stage_session(project=_make_project(linked=False))
    observation = session.observe()
    locked = _execute(session, SetTrackLockEdit("track-v1", True))
    assert locked.status is ProjectEditStatus.COMMITTED

    rejected = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                SplitClipEdit(
                    "clip-v1",
                    Time.seconds(3),
                    "clip-v1-right",
                    (_VIDEO_ELEMENT + "-r",),
                ),
            ),
            name="Split clip",
        )
    )

    assert rejected.status is ProjectEditStatus.REJECTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(2))
    )
    assert len(timeline.get_track("track-v1").items) == 1


def test_split_edit_save_reopen_round_trip_keeps_left_identity() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    result = _execute(
        session,
        SplitClipEdit(
            "clip-v1",
            Time.seconds(3),
            "clip-v1-right",
            (_VIDEO_ELEMENT + "-r", _AUDIO_ELEMENT + "-r"),
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED

    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/split.movix")
    reopened = project_from_bytes(
        project_to_bytes(
            session.observe().project,
            target_context=context,
        ),
        source_context=context,
    )
    timeline = reopened.timeline
    left = timeline.get_clip("clip-v1")
    right = timeline.get_clip("clip-v1-right")
    assert left.timeline_range == TimeRange(Time.seconds(2), Time.seconds(1))
    assert [element.id for element in left.elements] == [
        _VIDEO_ELEMENT,
        _AUDIO_ELEMENT,
    ]
    assert right.timeline_range == TimeRange(Time.seconds(3), Time.seconds(1))
    assert [element.id for element in right.elements] == [
        _VIDEO_ELEMENT + "-r",
        _AUDIO_ELEMENT + "-r",
    ]
