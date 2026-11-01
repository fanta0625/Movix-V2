"""Native Project editing tests for AppendClipsEdit and atomic Append.

Migrated to the sole composite ``Clip -> Element`` model: Append places exactly
one composite Clip at the Timeline content EOS on one Media Track, with one
history entry and exact Undo/Redo.
"""

from __future__ import annotations

from fractions import Fraction

from movix.app import TimelineEditCoordinator
from movix.app.placement import PlacementRequest
from movix.core import (
    AudioStream,
    ConformPolicy,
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
from movix.core._placement import PlacementComponent
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    ProjectEditingErrorCode,
    ProjectEditStatus,
)
from tests.app.test_track_add_remove import stage_session
from tests.core.support import insert_media_clip, video_baseline_for


def _make_project(
    confirmed_stream_ids: tuple[str, ...] = ("video-0", "audio-0"),
) -> Project:
    project = Project.create(
        name="Append Test Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")

    project.add_asset(
        asset_id="asset-1",
        name="Test Media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/test.mov",
        ),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=Time.seconds(1),
            frame_rate=FrameRate(30, 1),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                frame_rate=FrameRate(30, 1),
                presentation_offset=Time.seconds(1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                presentation_offset=Time.seconds(1),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 1),
            ),
        ),
        confirmed_stream_ids=confirmed_stream_ids,
    )
    return project


def _video(element_id, source, conform=ConformPolicy.NONE) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "video-0",
        ElementKind.VIDEO,
        source,
        presentation_offset=Time.seconds(1),
        stream_duration=Time.seconds(20),
        conform=conform,
    )


def _audio(element_id, source) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "audio-0",
        ElementKind.AUDIO,
        source,
        presentation_offset=Time.seconds(1),
        stream_duration=Time.seconds(20),
    )


def _request(*, clip_id, source, track_id="track-v1", audio=True, conform=ConformPolicy.NONE):
    components = [_video(f"{clip_id}-v", source, conform)]
    if audio:
        components.append(_audio(f"{clip_id}-a", source))
    return PlacementRequest(
        clip_id=clip_id,
        name=clip_id,
        track_id=track_id,
        components=tuple(components),
        primary_element_id=f"{clip_id}-v",
    )


def test_empty_sequence_append_linked_av() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        request=_request(
            clip_id="clip-av",
            source=TimeRange(Time.seconds(2), Time.seconds(5)),
        ),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.duration == Time.seconds(5)
    assert len(timeline.get_track("track-v1").items) == 1
    assert len(timeline.get_track("track-a1").items) == 0
    clip = timeline.get_clip("clip-av")
    assert clip.timeline_range == TimeRange(Time.zero(), Time.seconds(5))
    assert [element.source_range for element in clip.elements] == [
        TimeRange(Time.seconds(1), Time.seconds(5)),
        TimeRange(Time.seconds(1), Time.seconds(5)),
    ]
    history = result.observation.history
    assert history.entry_count == 1
    assert history.next_undo is not None
    assert history.next_undo.impact_summary == ("clip-av",)


def test_non_empty_sequence_append_at_content_eos() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(
        editor, editor.project,
        track_id="track-v1", clip_id="clip-v1", asset_id="asset-1",
        stream_id="video-0", at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
    )
    insert_media_clip(
        editor, editor.project,
        track_id="track-a1", clip_id="clip-a1", asset_id="asset-1",
        stream_id="audio-0", at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(6)),
    )
    assert project.timeline.duration == Time.seconds(6)

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        request=_request(
            clip_id="clip-v2",
            source=TimeRange(Time.seconds(2), Time.seconds(3)),
        ),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 2
    appended = timeline.get_clip("clip-v2")
    assert appended.timeline_range == TimeRange(Time.seconds(6), Time.seconds(3))
    assert timeline.duration == Time.seconds(9)


def test_video_only_append() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        request=_request(
            clip_id="clip-v",
            source=TimeRange(Time.seconds(1), Time.seconds(4)),
            audio=False,
        ),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 1
    assert len(timeline.get_track("track-a1").items) == 0
    assert result.observation.history.next_undo.impact_summary == ("clip-v",)


def test_audio_only_append() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        request=_request(
            clip_id="clip-a",
            source=TimeRange(Time.seconds(1), Time.seconds(4)),
            track_id="track-a1",
            audio=False,
        ),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 0
    assert len(timeline.get_track("track-a1").items) == 1
    assert result.observation.history.next_undo.impact_summary == ("clip-a",)


def test_incompatible_framerate_video_conforms_nearest_frame() -> None:
    project = _make_project()
    project.add_asset(
        asset_id="asset-25fps",
        name="25fps Media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/25fps.mov",
        ),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(10),
            frame_rate=FrameRate(25, 1),
        ),
        streams=(
            VideoStream(
                id="v-25",
                duration=Time.seconds(10),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("v-25",),
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    component = PlacementComponent(
        "clip-25-v",
        "asset-25fps",
        "v-25",
        ElementKind.VIDEO,
        TimeRange(Time.zero(), Time.seconds(2)),
        presentation_offset=Time.zero(),
        stream_duration=Time.seconds(10),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    result = coordinator.append(
        request=PlacementRequest(
            clip_id="clip-25",
            name="clip-25",
            track_id="track-v1",
            components=(component,),
            primary_element_id="clip-25-v",
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    clip = session.observe().project.timeline.get_clip("clip-25")
    assert clip.elements[0].conform is ConformPolicy.NEAREST_FRAME


def test_append_rejected_when_target_track_locked() -> None:
    project = _make_project()
    project.edit_timeline(project.timeline.id).set_track_locked("track-v1", True)

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        request=_request(
            clip_id="clip-av",
            source=TimeRange(Time.seconds(2), Time.seconds(5)),
        ),
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    assert result.error.cause_code == ErrorCode.TRACK_LOCKED.value

    obs = session.observe()
    assert len(obs.project.timeline.get_track("track-v1").items) == 0
    assert obs.editing.history.entry_count == 0


def test_append_rejected_when_target_track_not_found() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        request=_request(
            clip_id="clip-av",
            source=TimeRange(Time.seconds(2), Time.seconds(5)),
            track_id="non-existent-track",
        ),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.ENTITY_NOT_FOUND.value


def test_append_rejected_when_source_out_of_bounds() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        request=_request(
            clip_id="clip-av",
            source=TimeRange(Time.zero(), Time.seconds(5)),
        ),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.SOURCE_OUT_OF_BOUNDS.value


def test_append_undo_redo_and_save_reopen() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        request=_request(
            clip_id="clip-av",
            source=TimeRange(Time.seconds(2), Time.seconds(4)),
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED

    undo_result = session.editing.undo(expected=session.observe().editing.version)
    assert undo_result.status is ProjectEditStatus.COMMITTED
    undone = session.observe().project.timeline
    assert len(undone.get_track("track-v1").items) == 0
    assert undone.duration == Time.zero()

    redo_result = session.editing.redo(expected=session.observe().editing.version)
    assert redo_result.status is ProjectEditStatus.COMMITTED
    redone = session.observe().project.timeline
    assert redone.get_clip("clip-av").id == "clip-av"

    target_context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/test.movix")
    reopened = project_from_bytes(
        project_to_bytes(session.observe().project, target_context=target_context),
        source_context=target_context,
    )
    assert reopened.timeline.get_clip("clip-av").id == "clip-av"
    assert len(reopened.timeline.get_clip("clip-av").elements) == 2
    assert reopened.timeline.duration == Time.seconds(4)
