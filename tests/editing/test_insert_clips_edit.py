"""Native Project editing tests for InsertClipsEdit and atomic Insert.

Migrated to the sole composite ``Clip -> Element`` model: an Insert request
carries one ordered component set that becomes exactly one Clip on one Media
Track, and displaces downstream content on the target plus every participating
``sync_locked`` Track.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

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
from tests.core.support import (
    insert_media_clip,
    make_caption_track,
    video_baseline_for,
)


def _make_project(
    confirmed_stream_ids: tuple[str, ...] = ("video-0", "audio-0"),
) -> Project:
    project = Project.create(
        name="Insert Test Project",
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
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=confirmed_stream_ids,
    )
    return project


def _video(element_id, source, *, conform=None) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "video-0",
        ElementKind.VIDEO,
        source,
        presentation_offset=Time.seconds(1),
        stream_duration=Time.seconds(20),
        conform=ConformPolicy.NONE if conform is None else conform,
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


def _request(
    *,
    clip_id="new-clip",
    track_id="track-v1",
    source=TimeRange(Time.seconds(2), Time.seconds(5)),
    audio=True,
) -> PlacementRequest:
    components = [_video(f"{clip_id}-v", source)]
    if audio:
        components.append(_audio(f"{clip_id}-a", source))
    return PlacementRequest(
        clip_id=clip_id,
        name=clip_id,
        track_id=track_id,
        components=tuple(components),
        primary_element_id=f"{clip_id}-v",
    )


def test_empty_sequence_insert_at_zero() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        record_time=Time.zero(),
        request=_request(),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 1
    assert len(timeline.get_track("track-a1").items) == 0
    clip = timeline.get_clip("new-clip")
    assert clip.timeline_range == TimeRange(Time.zero(), Time.seconds(5))
    assert [element.source_range for element in clip.elements] == [
        TimeRange(Time.seconds(1), Time.seconds(5)),
        TimeRange(Time.seconds(1), Time.seconds(5)),
    ]
    assert timeline.duration == Time.seconds(5)


def test_empty_sequence_insert_at_non_zero() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        record_time=Time.seconds(3),
        request=_request(),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip("new-clip").timeline_range == TimeRange(
        Time.seconds(3), Time.seconds(5)
    )
    assert timeline.duration == Time.seconds(8)


def _insert_existing(editor, *, track_id, clip_id, at, duration):
    insert_media_clip(
        editor,
        editor.project,
        track_id=track_id,
        clip_id=clip_id,
        asset_id="asset-1",
        stream_id="video-0",
        at=at,
        source_range=TimeRange(Time.zero(), duration),
    )


def test_non_empty_insert_displaces_participating_tracks() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2", sync_locked=True)
    editor.add_track(name="A2", kind=TrackKind.MEDIA, track_id="track-a2", sync_locked=False)
    _insert_existing(editor, track_id="track-v1", clip_id="clip-v1-late", at=Time.seconds(10), duration=Time.seconds(10))
    _insert_existing(editor, track_id="track-v2", clip_id="clip-v2-late", at=Time.seconds(12), duration=Time.seconds(6))
    _insert_existing(editor, track_id="track-a2", clip_id="clip-a2-late", at=Time.seconds(10), duration=Time.seconds(10))

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        record_time=Time.seconds(10),
        request=_request(clip_id="new-clip", source=TimeRange(Time.seconds(2), Time.seconds(4))),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    v1_items = timeline.get_track("track-v1").items
    assert [item.id for item in v1_items] == ["new-clip", "clip-v1-late"]
    assert v1_items[1].timeline_range == TimeRange(Time.seconds(14), Time.seconds(10))
    # sync_locked=True participates
    assert timeline.get_clip("clip-v2-late").timeline_range == TimeRange(
        Time.seconds(16), Time.seconds(6)
    )
    # sync_locked=False non-target stays put
    assert timeline.get_clip("clip-a2-late").timeline_range == TimeRange(
        Time.seconds(10), Time.seconds(10)
    )


def test_video_only_insert() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    _insert_existing(editor, track_id="track-v1", clip_id="v1-late", at=Time.seconds(5), duration=Time.seconds(5))
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        record_time=Time.seconds(5),
        request=_request(
            clip_id="v1-new",
            source=TimeRange(Time.seconds(1), Time.seconds(3)),
            audio=False,
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    v_track = timeline.get_track("track-v1")
    assert [item.id for item in v_track.items] == ["v1-new", "v1-late"]
    assert v_track.items[1].timeline_range == TimeRange(Time.seconds(8), Time.seconds(5))
    assert len(timeline.get_clip("v1-new").elements) == 1


def test_audio_only_insert() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        record_time=Time.seconds(2),
        request=PlacementRequest(
            clip_id="a1-new",
            name="a1-new",
            track_id="track-a1",
            components=(_audio("a1-new-element", TimeRange(Time.seconds(1), Time.seconds(4))),),
            primary_element_id="a1-new-element",
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    a_track = timeline.get_track("track-a1")
    assert [item.id for item in a_track.items] == ["a1-new"]
    assert a_track.items[0].timeline_range == TimeRange(Time.seconds(2), Time.seconds(4))


def test_insert_rejected_when_target_track_locked() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_track_locked("track-v1", True)
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        record_time=Time.zero(),
        request=_request(),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    assert result.error.cause_code == ErrorCode.TRACK_LOCKED.value


def test_insert_rejected_when_sync_locked_track_with_clips_to_shift_is_locked() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2", sync_locked=True)
    _insert_existing(editor, track_id="track-v2", clip_id="v2-late", at=Time.seconds(10), duration=Time.seconds(5))
    editor.set_track_locked("track-v2", True)

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        record_time=Time.seconds(5),
        request=_request(source=TimeRange(Time.seconds(2), Time.seconds(4))),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    assert result.error.cause_code == ErrorCode.TRACK_LOCKED.value


def test_insert_rejected_when_clip_collision() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    _insert_existing(editor, track_id="track-v1", clip_id="straddle-clip", at=Time.zero(), duration=Time.seconds(10))
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        record_time=Time.seconds(5),
        request=_request(source=TimeRange(Time.seconds(1), Time.seconds(3))),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.INVALID_OPERATION.value


def test_insert_undo_redo_and_save_reopen() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    _insert_existing(editor, track_id="track-v1", clip_id="orig-v", at=Time.seconds(10), duration=Time.seconds(5))
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        record_time=Time.seconds(10),
        request=_request(clip_id="new-clip", source=TimeRange(Time.seconds(2), Time.seconds(4))),
    )
    assert result.status is ProjectEditStatus.COMMITTED

    undo_result = session.editing.undo(expected=session.observe().editing.version)
    assert undo_result.status is ProjectEditStatus.COMMITTED
    undone = session.observe().project.timeline
    assert [item.id for item in undone.get_track("track-v1").items] == ["orig-v"]

    redo_result = session.editing.redo(expected=session.observe().editing.version)
    assert redo_result.status is ProjectEditStatus.COMMITTED
    redone = session.observe().project.timeline
    assert [item.id for item in redone.get_track("track-v1").items] == ["new-clip", "orig-v"]
    assert redone.get_clip("orig-v").timeline_range.start == Time.seconds(14)

    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/test.movix")
    reopened = project_from_bytes(
        project_to_bytes(session.observe().project, target_context=context),
        source_context=context,
    )
    assert [item.id for item in reopened.timeline.get_track("track-v1").items] == [
        "new-clip",
        "orig-v",
    ]
    assert len(reopened.timeline.get_clip("new-clip").elements) == 2


def test_insert_rejected_when_source_out_of_bounds() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        record_time=Time.zero(),
        request=_request(source=TimeRange(Time.zero(), Time.seconds(5)), audio=False),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.SOURCE_OUT_OF_BOUNDS.value


def test_insert_invalid_shift_participation_rejected_without_side_effects() -> None:
    from movix.editing import InsertClipsEdit, ProjectEditRequest

    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        name="S1",
        kind=TrackKind.CAPTION,
        track_id="track-s1",
        sync_locked=False,
        caption=make_caption_track(),
    )
    _, session = stage_session(project=project)

    observation = session.observe()
    before = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                InsertClipsEdit(
                    components=_request(
                        source=TimeRange(Time.seconds(2), Time.seconds(3)),
                        audio=False,
                    ).components,
                    clip_id="new-clip",
                    name="new-clip",
                    track_id="track-v1",
                    at=Time.zero(),
                    shift_track_ids=("track-s1",),
                    primary_element_id="new-clip-v",
                ),
            ),
            name="Insert with invalid shift participation",
        )
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.INVALID_OPERATION.value
    assert result.error.details.get("entity_id") == "track-s1"

    after = session.observe()
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.session_revision == before.state.session_revision
    assert after.state.is_dirty == before.state.is_dirty
