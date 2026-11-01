"""Editing-level tests for atomic explicit-position placement.

Migrated to the sole composite ``Clip -> Element`` model: one placement request
carries an ordered set of Components and produces exactly one Clip on one Media
Track, with one history entry and exact Undo/Redo.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import TimelineEditCoordinator
from movix.app.placement import PlacementRequest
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
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._placement import PlacementComponent
from movix.editing import (
    AddTrackEdit,
    PlaceClipsEdit,
    ProjectEditingErrorCode,
    ProjectEditRequest,
    ProjectEditStatus,
)
from tests.app.test_track_add_remove import stage_session
from tests.core.support import insert_media_clip, video_baseline_for


def _make_project() -> Project:
    project = Project.create(
        name="Place Editing Project",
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
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    return project


def _video(element_id="clip-1-v", *, source=TimeRange(Time.seconds(2), Time.seconds(5))) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "video-0",
        ElementKind.VIDEO,
        source,
        presentation_offset=Time.seconds(1),
        stream_duration=Time.seconds(20),
    )


def _audio(element_id="clip-1-a", *, source=TimeRange(Time.seconds(2), Time.seconds(5))) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "audio-0",
        ElementKind.AUDIO,
        source,
        presentation_offset=Time.seconds(1),
        stream_duration=Time.seconds(20),
    )


def _request(*, clip_id="clip-1", track_id="track-v1", components=None, primary="clip-1-v") -> PlacementRequest:
    return PlacementRequest(
        clip_id=clip_id,
        name=clip_id,
        track_id=track_id,
        components=tuple(components) if components is not None else (_video(), _audio()),
        primary_element_id=primary,
    )


def test_place_clips_edit_adds_linked_pair_at_explicit_position() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.place(
        at=Time.seconds(4),
        request=_request(),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 1
    assert len(timeline.get_track("track-a1").items) == 0
    clip = timeline.get_clip("clip-1")
    assert clip.timeline_range == TimeRange(Time.seconds(4), Time.seconds(5))
    video, audio = clip.elements
    # Local source start honours the Stream presentation offset.
    assert video.source_range.start == Time.seconds(1)
    assert audio.source_range.start == Time.seconds(1)
    history = result.observation.history
    assert history.entry_count == 1
    assert history.next_undo is not None
    assert history.next_undo.impact_summary == ("clip-1",)


def test_place_clips_edit_ignores_content_eos() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(
        editor,
        editor.project,
        track_id="track-v1",
        clip_id="existing",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        element_id="existing-v",
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.place(
        at=Time.seconds(5),
        request=_request(
            clip_id="clip-2",
            components=(_video("clip-2-v", source=TimeRange(Time.seconds(1), Time.seconds(1))),),
            primary="clip-2-v",
        ),
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.duration == Time.seconds(6)
    assert timeline.get_clip("clip-2").timeline_range.start == Time.seconds(5)


def test_place_clips_edit_collision_is_atomic() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(
        editor,
        editor.project,
        track_id="track-v1",
        clip_id="existing",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(2),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        element_id="existing-v",
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.place(
        at=Time.seconds(3),
        request=_request(),
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.CLIP_OVERLAP.value
    timeline = session.observe().project.timeline
    # No half pair: the audio element was never placed separately.
    assert len(timeline.get_track("track-a1").items) == 0
    assert len(timeline.get_track("track-v1").items) == 1


def test_place_clips_edit_locked_track_is_rejected() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_track_locked("track-v1", True)
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.place(
        at=Time.seconds(1),
        request=_request(
            components=(_video("clip-1-v", source=TimeRange(Time.seconds(1), Time.seconds(1))),),
            primary="clip-1-v",
        ),
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.TRACK_LOCKED.value
    assert session.observe().editing.history.entry_count == 0
    assert len(session.observe().project.timeline.get_track("track-v1").items) == 0


def test_place_clips_edit_requires_a_component_and_a_frame_aligned_time() -> None:
    with pytest.raises((TypeError, ValueError)):
        PlaceClipsEdit(
            components=(),
            clip_id="clip-1",
            name="clip-1",
            track_id="track-v1",
            at=Time.zero(),
            primary_element_id="clip-1-v",
        )
    with pytest.raises(TypeError, match="at must be a Time"):
        PlaceClipsEdit(
            components=(_video(),),
            clip_id="clip-1",
            name="clip-1",
            track_id="track-v1",
            at="0s",
            primary_element_id="clip-1-v",
        )


def test_place_clips_edit_undo_removes_the_placed_pair() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    coordinator.place(
        at=Time.zero(),
        request=_request(
            components=(_video("clip-1-v", source=TimeRange(Time.seconds(1), Time.seconds(1))), _audio("clip-1-a", source=TimeRange(Time.seconds(1), Time.seconds(1)))),
            primary="clip-1-v",
        ),
    )
    assert len(session.observe().project.timeline.get_track("track-v1").items) == 1

    session.undo_editing(expected=session.observe().editing.version)
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 0
    assert len(timeline.get_track("track-a1").items) == 0

    session.redo_editing(expected=session.observe().editing.version)
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 1
    assert len(timeline.get_clip("clip-1").elements) == 2


def _make_untracked_project() -> Project:
    project = Project.create(
        name="Empty Timeline Place Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Test Media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/test.mov",
        ),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=Time.zero(),
            frame_rate=FrameRate(30, 1),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                frame_rate=FrameRate(30, 1),
                presentation_offset=Time.zero(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                presentation_offset=Time.zero(),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 1),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    return project


def _untracked_components():
    element = PlacementComponent(
        "clip-v-element",
        "asset-1",
        "video-0",
        ElementKind.VIDEO,
        TimeRange(Time.zero(), Time.seconds(2)),
        presentation_offset=Time.zero(),
        stream_duration=Time.seconds(20),
    )
    return element


def _place_operation(**overrides: object) -> PlaceClipsEdit:
    values: dict[str, object] = {
        "components": (_untracked_components(),),
        "clip_id": "clip-v",
        "name": "clip-v",
        "track_id": "new-v",
        "at": Time.seconds(1),
        "primary_element_id": "clip-v-element",
    }
    values.update(overrides)
    return PlaceClipsEdit(**values)  # type: ignore[arg-type]


def test_add_track_and_place_is_one_atomic_undoable_entry() -> None:
    _, session = stage_session(project=_make_untracked_project())
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                AddTrackEdit(kind=TrackKind.MEDIA, name="V1", track_id="new-v"),
                _place_operation(),
            ),
            name="Place into new tracks",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    state = session.observe()
    assert state.editing.history.entry_count == 1
    timeline = state.project.timeline
    assert [track.name for track in timeline.tracks] == ["V1"]
    assert timeline.get_track("new-v").items[0].id == "clip-v"

    session.editing.undo(expected=session.observe().editing.version)
    assert tuple(session.observe().project.timeline.tracks) == ()
    session.editing.redo(expected=session.observe().editing.version)
    restored = session.observe().project.timeline
    assert [track.id for track in restored.tracks] == ["new-v"]
    assert restored.get_track("new-v").items[0].id == "clip-v"


def test_add_track_must_precede_the_placement_in_the_request() -> None:
    _, session = stage_session(project=_make_untracked_project())
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                _place_operation(),
                AddTrackEdit(kind=TrackKind.MEDIA, name="V1", track_id="new-v"),
            ),
            name="Invalid ordering",
        )
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    # Applying the placement before the Track exists is a rejected transaction;
    # no partial Track or Clip survives.
    assert result.error.cause_code == ErrorCode.ENTITY_NOT_FOUND.value
    assert tuple(session.observe().project.timeline.tracks) == ()


def test_add_track_composite_only_permits_place_clips() -> None:
    _, session = stage_session(project=_make_project())
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                AddTrackEdit(kind=TrackKind.MEDIA, name="V2", track_id="new-v2"),
                PlaceClipsEdit(
                    components=(_video("clip-v2-element"),),
                    clip_id="clip-v2",
                    name="clip-v2",
                    track_id="new-v2",
                    at=Time.seconds(1),
                    primary_element_id="clip-v2-element",
                ),
            ),
            name="Place a video only into a new track",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert session.observe().editing.history.entry_count == 1
    assert [track.name for track in session.observe().project.timeline.tracks] == [
        "V1",
        "A1",
        "V2",
    ]


def test_add_track_composite_rejects_other_track_operations() -> None:
    _, session = stage_session(project=_make_project())
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                AddTrackEdit(kind=TrackKind.MEDIA, name="V2", track_id="new-v2"),
                PlaceClipsEdit(
                    components=(_video("clip-v2-element", source=TimeRange(Time.zero(), Time.seconds(2))),),
                    clip_id="clip-v2",
                    name="clip-v2",
                    track_id="new-v2",
                    at=Time.seconds(1),
                    primary_element_id="clip-v2-element",
                ),
                # A second, non-placement graph operation must not ride along.
                PlaceClipsEdit(
                    components=(_video("clip-v3-element", source=TimeRange(Time.zero(), Time.seconds(1))),),
                    clip_id="clip-v3",
                    name="clip-v3",
                    track_id="new-v2",
                    at=Time.seconds(5),
                    primary_element_id="clip-v3-element",
                ),
            ),
            name="Two placements with a new track",
        )
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == 0
    assert "new-v2" not in [
        track.id for track in session.observe().project.timeline.tracks
    ]
