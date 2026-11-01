"""Native Project editing tests for OverwriteClipsEdit and atomic Overwrite.

Migrated to the sole composite ``Clip -> Element`` model: Overwrite replaces
target-Track content intersecting one composite Clip's range, keeps the
retained left/right residues with stable identity, and never shifts content
after the range.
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
    OverwriteClipsEdit,
    ProjectEditingErrorCode,
    ProjectEditStatus,
)
from tests.app.test_track_add_remove import stage_session
from tests.core.support import insert_media_clip, video_baseline_for


def _make_project(
    confirmed_stream_ids: tuple[str, ...] = ("video-0", "audio-0"),
) -> Project:
    project = Project.create(
        name="Overwrite Test Project",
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


def _video(element_id, source) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "video-0",
        ElementKind.VIDEO,
        source,
        presentation_offset=Time.seconds(1),
        stream_duration=Time.seconds(20),
        conform=ConformPolicy.NONE,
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


def _request(*, clip_id="new-clip", track_id="track-v1", source, audio=True):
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


def test_overwrite_empty_sequence_places_linked_pair() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.overwrite(
        record_time=Time.zero(),
        request=_request(clip_id="new-clip", source=TimeRange(Time.seconds(2), Time.seconds(5))),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    clip = timeline.get_clip("new-clip")
    assert clip.timeline_range == TimeRange(Time.zero(), Time.seconds(5))
    assert len(clip.elements) == 2
    assert [element.source_range for element in clip.elements] == [
        TimeRange(Time.seconds(1), Time.seconds(5)),
        TimeRange(Time.seconds(1), Time.seconds(5)),
    ]


def test_overwrite_crosses_clip_boundary_and_keeps_after_content() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(
        editor, editor.project,
        track_id="track-v1", clip_id="clip-v1", asset_id="asset-1",
        stream_id="video-0", at=Time.zero(),
        source_range=TimeRange(Time.seconds(1), Time.seconds(6)),
    )
    insert_media_clip(
        editor, editor.project,
        track_id="track-v1", clip_id="clip-v2", asset_id="asset-1",
        stream_id="video-0", at=Time.seconds(6),
        source_range=TimeRange(Time.seconds(1), Time.seconds(4)),
    )

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.overwrite(
        record_time=Time.seconds(4),
        request=_request(
            clip_id="new-clip",
            source=TimeRange(Time.seconds(2), Time.seconds(4)),
            audio=False,
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    items = timeline.get_track("track-v1").items
    assert [item.id for item in items] == ["clip-v1", "new-clip", "clip-v2"]
    assert items[0].timeline_range == TimeRange(Time.zero(), Time.seconds(4))
    assert items[1].timeline_range == TimeRange(Time.seconds(4), Time.seconds(4))
    # clip-v2 is trimmed to start at 8s, keeping identity, and nothing is shifted.
    assert items[2].timeline_range == TimeRange(Time.seconds(8), Time.seconds(2))
    assert timeline.duration == Time.seconds(10)


def test_video_only_overwrite() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.overwrite(
        record_time=Time.seconds(2),
        request=_request(
            clip_id="new-v",
            source=TimeRange(Time.seconds(1), Time.seconds(3)),
            audio=False,
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert [item.id for item in timeline.get_track("track-v1").items] == ["new-v"]
    assert timeline.get_track("track-a1").items == ()


def test_audio_only_overwrite() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.overwrite(
        record_time=Time.seconds(2),
        request=PlacementRequest(
            clip_id="new-a",
            name="new-a",
            track_id="track-a1",
            components=(_audio("new-a-element", TimeRange(Time.seconds(1), Time.seconds(4))),),
            primary_element_id="new-a-element",
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert [item.id for item in timeline.get_track("track-a1").items] == ["new-a"]
    assert timeline.get_track("track-v1").items == ()


def test_overwrite_rejected_when_target_track_locked() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_track_locked("track-v1", True)

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.overwrite(
        record_time=Time.zero(),
        request=_request(
            clip_id="new-clip",
            source=TimeRange(Time.seconds(2), Time.seconds(3)),
            audio=False,
        ),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    assert result.error.cause_code == ErrorCode.TRACK_LOCKED.value


def test_overwrite_rejected_when_source_out_of_bounds() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.overwrite(
        record_time=Time.zero(),
        request=_request(
            clip_id="new-clip",
            source=TimeRange(Time.zero(), Time.seconds(5)),
            audio=False,
        ),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.SOURCE_OUT_OF_BOUNDS.value


def test_overwrite_stale_revision_rejected_without_side_effects() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    stale_version = session.observe().editing.version

    coordinator.add_track(kind=TrackKind.MEDIA, name="V2")
    assert session.observe().editing.version.project_revision == 1

    result = coordinator.overwrite(
        record_time=Time.zero(),
        request=_request(
            clip_id="new-clip",
            source=TimeRange(Time.seconds(2), Time.seconds(3)),
            audio=False,
        ),
        expected=stale_version,
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert session.observe().editing.history.entry_count == 1


def test_overwrite_undo_redo_and_save_reopen() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(
        editor, editor.project,
        track_id="track-v1", clip_id="orig-v", asset_id="asset-1",
        stream_id="video-0", at=Time.zero(),
        source_range=TimeRange(Time.seconds(1), Time.seconds(10)),
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.overwrite(
        record_time=Time.seconds(2),
        request=_request(
            clip_id="new-clip",
            source=TimeRange(Time.seconds(2), Time.seconds(3)),
            audio=False,
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 3

    assert (
        session.editing.undo(expected=session.observe().editing.version).status
        is ProjectEditStatus.COMMITTED
    )
    undone = session.observe().project.timeline
    assert [item.id for item in undone.get_track("track-v1").items] == ["orig-v"]
    assert undone.get_track("track-v1").items[0].timeline_range == (
        TimeRange(Time.zero(), Time.seconds(10))
    )
    assert undone.get_track("track-a1").items == ()

    assert (
        session.editing.redo(expected=session.observe().editing.version).status
        is ProjectEditStatus.COMMITTED
    )
    redone = session.observe().project.timeline
    assert len(redone.get_track("track-v1").items) == 3

    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/test.movix")
    reopened = project_from_bytes(
        project_to_bytes(session.observe().project, target_context=context),
        source_context=context,
    )
    assert len(reopened.timeline.get_track("track-v1").items) == 3


def test_overwrite_requires_at_least_one_component() -> None:
    from movix.core import CoreError

    with pytest.raises(CoreError, match="at least one component"):
        PlacementRequest(
            clip_id="clip-1",
            name="clip-1",
            track_id="track-v1",
            components=(),
            primary_element_id="clip-1-v",
        )


def test_overwrite_clips_edit_validates_payload() -> None:
    with pytest.raises((TypeError, ValueError)):
        OverwriteClipsEdit(
            components=(),
            clip_id="clip-1",
            name="clip-1",
            track_id="track-v1",
            at=Time.zero(),
            primary_element_id="clip-1-v",
        )
    with pytest.raises(TypeError, match="at must be a Time"):
        OverwriteClipsEdit(
            components=(_video("clip-1-v", TimeRange(Time.zero(), Time.seconds(3))),),
            clip_id="clip-1",
            name="clip-1",
            track_id="track-v1",
            at="0",  # type: ignore[arg-type]
            primary_element_id="clip-1-v",
        )
