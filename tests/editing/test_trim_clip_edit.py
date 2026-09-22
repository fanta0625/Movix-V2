"""Native Project editing tests for atomic bidirectional clip trim.

Migrated to the sole composite ``Clip -> Element`` model: a linked audio/video
edit is one Clip with two Elements, so trimming trims every Element of that
single container in one history entry.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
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
    SetTrackLockEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
)
from tests.app.test_track_add_remove import stage_session


def _make_project(*, linked: bool) -> Project:
    project = Project.create(
        name="Trim Edit",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Trim media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/trim.mov",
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
    if linked:
        components.append(
            PlacementComponent(
                "clip-a1-element",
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


def _execute(coordinator_session, operation):
    observation = coordinator_session.observe()
    return coordinator_session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(operation,),
            name="Trim clip",
        )
    )


def test_trim_start_edit_expands_to_linked_pair_once() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    result = _execute(session, TrimClipStartEdit("clip-v1", Time(75, 30)))

    assert result.status is ProjectEditStatus.COMMITTED
    clip = session.observe().project.timeline.get_clip("clip-v1")
    assert clip.timeline_range == TimeRange(Time(75, 30), Time(45, 30))
    video, audio = clip.elements
    assert video.id == "clip-v1-element"
    assert audio.id == "clip-a1-element"
    # Both members of the single container advance their source window together.
    assert video.source_range == TimeRange(Time(75, 30), Time(45, 30))
    assert audio.source_range == video.source_range
    assert result.observation.history.entry_count == 1


def test_trim_end_edit_expands_to_linked_pair_once() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    result = _execute(session, TrimClipEndEdit("clip-v1", Time.seconds(3)))

    assert result.status is ProjectEditStatus.COMMITTED
    clip = session.observe().project.timeline.get_clip("clip-v1")
    assert clip.timeline_range == TimeRange(Time.seconds(2), Time.seconds(1))
    video, audio = clip.elements
    assert video.source_range == TimeRange(Time.seconds(2), Time.seconds(1))
    assert audio.source_range == video.source_range
    assert result.observation.history.entry_count == 1


def test_trim_edit_updates_only_the_addressed_unlinked_clip() -> None:
    project = _make_project(linked=False)
    editor = project.edit_timeline(project.timeline.id)
    second = assemble_clip(
        clip_id="clip-v2",
        name="clip-v2",
        at=Time.seconds(6),
        components=(
            PlacementComponent(
                "clip-v2-element",
                "asset-1",
                "video-0",
                ElementKind.VIDEO,
                TimeRange(Time.seconds(3), Time.seconds(1)),
                presentation_offset=Time.seconds(1),
                stream_duration=Time.seconds(10),
            ),
        ),
    )
    editor.insert_clip("track-v1", second)
    _, session = stage_session(project=project)
    result = _execute(session, TrimClipEndEdit("clip-v1", Time.seconds(3)))

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(1))
    )
    assert timeline.get_clip("clip-v2").timeline_range == (
        TimeRange(Time.seconds(6), Time.seconds(1))
    )


def test_trim_edit_rejects_locked_track_atomically() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    locked = _execute(session, SetTrackLockEdit("track-v1", True))
    assert locked.status is ProjectEditStatus.COMMITTED

    result = _execute(session, TrimClipEndEdit("clip-v1", Time.seconds(3)))

    assert result.status is ProjectEditStatus.REJECTED
    clip = session.observe().project.timeline.get_clip("clip-v1")
    assert clip.timeline_range == TimeRange(Time.seconds(2), Time.seconds(2))
    assert result.observation.history.entry_count == 1


def test_trim_edit_rejects_stale_expected_and_zero_length() -> None:
    _, session = stage_session(project=_make_project(linked=False))
    no_op = _execute(session, TrimClipEndEdit("clip-v1", Time.seconds(4)))
    assert no_op.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.history.entry_count == 0

    observation = session.observe()
    stale = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(SetTrackLockEdit("track-v1", True),),
            name="Lock track",
        )
    )
    assert stale.status is ProjectEditStatus.COMMITTED

    rejected = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(TrimClipEndEdit("clip-v1", Time.seconds(3)),),
            name="Trim clip",
        )
    )
    assert rejected.status is ProjectEditStatus.REJECTED
    assert session.observe().project.timeline.get_clip("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(2))
    )


@pytest.mark.parametrize("operation", [
    TrimClipStartEdit("clip-v1", Time.seconds(4)),
    TrimClipEndEdit("clip-v1", Time.seconds(2)),
])
def test_trim_edit_rejects_zero_length_clip(operation) -> None:
    _, session = stage_session(project=_make_project(linked=False))
    result = _execute(session, operation)
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == 0


@pytest.mark.parametrize("operation", [
    TrimClipStartEdit("clip-v1", Time(75, 30)),
    TrimClipEndEdit("clip-v1", Time.seconds(3)),
])
def test_trim_edit_save_reopen_round_trip(operation) -> None:
    _, session = stage_session(project=_make_project(linked=True))
    result = _execute(session, operation)
    assert result.status is ProjectEditStatus.COMMITTED

    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/trim.movix")
    reopened = project_from_bytes(
        project_to_bytes(
            session.observe().project,
            target_context=context,
        ),
        source_context=context,
    )
    clip = reopened.timeline.get_clip("clip-v1")
    assert [element.id for element in clip.elements] == [
        "clip-v1-element",
        "clip-a1-element",
    ]
    video, audio = clip.elements
    assert video.source_range == audio.source_range
