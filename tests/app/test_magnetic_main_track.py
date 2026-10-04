"""Focused planning tests for the first main-Track magnetic slice.

These tests pin the ``TE-REQ-095``-``TE-REQ-112`` product examples on the pure
app planner: nearest-boundary insertion, magnetic delete compaction, and
magnetic reorder. Sync-lock participation is asserted by exact time values.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app.magnetic import (
    MagneticPlanCode,
    MagneticPlanRejection,
    main_track_content_end,
    magnetic_boundary,
    media_drop_time,
    plan_magnetic_delete,
    plan_magnetic_move,
)
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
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
from movix.editing import DeleteClipEdit, MoveClipEdit, MoveClipsEdit
from tests.core.support import insert_media_clip, insert_subtitle_clip


RATE = FrameRate(30, 1)


def _seconds(value: int) -> Time:
    return Time.frames(value * 30, RATE)


def _make_project() -> Project:
    project = Project.create(
        name="Magnetic",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=RATE,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/magnetic.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=_seconds(60),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=_seconds(60),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    editor.add_track(name="S1", kind=TrackKind.SUBTITLE, track_id="track-s1")
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.set_track_sync_locked("track-v2", False)

    for clip_id, start, duration in (
        ("clip-a", 0, 3),
        ("clip-b", 3, 4),
        ("clip-c", 7, 2),
    ):
        insert_media_clip(editor, editor.project,
            track_id="track-v1",
            asset_id="asset-1",
            stream_id="video-0",
            at=_seconds(start),
            source_range=TimeRange(_seconds(0), _seconds(duration)),
            clip_id=clip_id,
        )
    # Independent downstream Audio and Subtitle content follows sync lock.
    for clip_id, track_id in (
        ("audio-downstream", "track-a1"),
        ("subtitle-downstream", "track-s1"),
    ):
        insert_subtitle_clip(editor,
            track_id=track_id,
            text=clip_id,
            timeline_range=TimeRange(_seconds(7), _seconds(2)),
            clip_id=clip_id,
        ) if track_id == "track-s1" else insert_media_clip(editor, editor.project,
            track_id=track_id,
            asset_id="asset-1",
            stream_id="audio-0",
            at=_seconds(7),
            source_range=TimeRange(_seconds(0), _seconds(2)),
            clip_id=clip_id,
        )
    # Non-sync-locked overlay keeps absolute time.
    insert_media_clip(editor, editor.project,
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(7),
        source_range=TimeRange(_seconds(0), _seconds(2)),
        clip_id="overlay-downstream",
    )
    return project


def _starts(timeline, track_id: str) -> dict[str, Time]:
    return {
        item.id: item.timeline_range.start
        for item in timeline.get_track(track_id).items
    }


def test_magnetic_boundary_follows_half_rule_and_neighbours() -> None:
    timeline = _make_project().timeline
    inside_first_half = magnetic_boundary(
        timeline=timeline, main_track_id="track-v1", at=_seconds(1)
    )
    inside_second_half = magnetic_boundary(
        timeline=timeline, main_track_id="track-v1", at=_seconds(2)
    )
    after_content = magnetic_boundary(
        timeline=timeline, main_track_id="track-v1", at=_seconds(20)
    )
    assert inside_first_half == _seconds(0)
    assert inside_second_half == _seconds(3)
    assert after_content == _seconds(9)


def test_main_track_content_end_is_the_last_item_end() -> None:
    timeline = _make_project().timeline
    assert main_track_content_end(
        timeline=timeline, main_track_id="track-v1"
    ) == _seconds(9)
    with pytest.raises(ValueError):
        main_track_content_end(timeline=timeline, main_track_id="track-s1")


def test_media_drop_time_empty_timeline_is_exact_zero() -> None:
    from movix.core import Project

    project = Project.create(
        name="Empty",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=RATE,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    assert media_drop_time(
        timeline=project.timeline,
        main_track_id=None,
        at=_seconds(7),
        magnetic=True,
        sequential_append=False,
    ) == Time.zero()


def test_media_drop_time_sequential_append_ignores_pointer_position() -> None:
    timeline = _make_project().timeline
    # In the auto main-Track sequential-append context the pointer time is
    # irrelevant: every drop lands immediately at the main content EOS.
    for pointer_time in (_seconds(1), _seconds(4), _seconds(30)):
        assert media_drop_time(
            timeline=timeline,
            main_track_id="track-v1",
            at=pointer_time,
            magnetic=True,
            sequential_append=True,
        ) == _seconds(9)


def test_media_drop_time_secondary_target_ignores_sequential_append() -> None:
    timeline = _make_project().timeline
    # ``TE-REQ-114``: the session-only sequential-append context only ever
    # applies to the main Track. A drop resolved onto a real non-main lane keeps
    # its own magnetic boundary instead of the main content EOS.
    for pointer_time in (_seconds(1), _seconds(4), _seconds(30)):
        assert media_drop_time(
            timeline=timeline,
            main_track_id="track-v1",
            target_track_id="track-v2",
            at=pointer_time,
            magnetic=True,
            sequential_append=True,
        ) == magnetic_boundary(
            timeline=timeline, main_track_id="track-v2", at=pointer_time
        )


def test_media_drop_time_main_target_uses_sequential_end() -> None:
    timeline = _make_project().timeline
    assert media_drop_time(
        timeline=timeline,
        main_track_id="track-v1",
        target_track_id="track-v1",
        at=_seconds(4),
        magnetic=True,
        sequential_append=True,
    ) == _seconds(9)


def test_media_drop_time_non_sequential_uses_nearest_boundary() -> None:
    timeline = _make_project().timeline
    assert media_drop_time(
        timeline=timeline,
        main_track_id="track-v1",
        at=_seconds(4),
        magnetic=True,
        sequential_append=False,
    ) == _seconds(3)


def test_media_drop_time_magnetic_off_keeps_exact_pointer_time() -> None:
    timeline = _make_project().timeline
    assert media_drop_time(
        timeline=timeline,
        main_track_id="track-v1",
        at=_seconds(4),
        magnetic=False,
        sequential_append=True,
    ) == _seconds(4)


def test_magnetic_delete_compacts_main_and_sync_locked_tracks() -> None:
    project = _make_project()
    plan = plan_magnetic_delete(
        timeline=project.timeline,
        main_track_id="track-v1",
        selected_clip_ids=("clip-b",),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    assert any(
        isinstance(operation, DeleteClipEdit)
        and operation.clip_id == "clip-b"
        for operation in plan
    )
    move = next(
        operation for operation in plan if isinstance(operation, MoveClipsEdit)
    )
    by_id = {entry.clip_id: entry.at for entry in move.moves}
    assert by_id["clip-c"] == _seconds(3)
    assert by_id["audio-downstream"] == _seconds(3)
    assert by_id["subtitle-downstream"] == _seconds(3)
    assert "overlay-downstream" not in by_id


def test_magnetic_reorder_moves_c_before_a() -> None:
    project = _make_project()
    plan = plan_magnetic_move(
        timeline=project.timeline,
        main_track_id="track-v1",
        primary_clip_id="clip-c",
        selected_clip_ids=("clip-c",),
        target_track_id="track-v1",
        at=_seconds(0),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    move = next(
        operation for operation in plan if isinstance(operation, MoveClipsEdit)
    )
    by_id = {entry.clip_id: entry.at for entry in move.moves}
    assert by_id["clip-c"] == _seconds(0)
    assert by_id["clip-a"] == _seconds(2)
    assert by_id["clip-b"] == _seconds(5)


def test_magnetic_move_rejects_non_magnetic_and_non_contiguous() -> None:
    project = _make_project()
    # Both source and target stay off the main Track: this is a plain exact
    # move and the magnetic planner must refuse to guess it.
    non_magnetic = plan_magnetic_move(
        timeline=project.timeline,
        main_track_id="track-v1",
        primary_clip_id="overlay-downstream",
        selected_clip_ids=("overlay-downstream",),
        target_track_id="track-v2",
        at=_seconds(0),
    )
    assert isinstance(non_magnetic, MagneticPlanRejection)
    assert non_magnetic.code is MagneticPlanCode.MOVE_NOT_MAGNETIC

    non_contiguous = plan_magnetic_delete(
        timeline=project.timeline,
        main_track_id="track-v1",
        selected_clip_ids=("clip-a", "clip-c"),
    )
    assert isinstance(non_contiguous, MagneticPlanRejection)
    assert non_contiguous.code is MagneticPlanCode.SELECTION_NOT_CONTIGUOUS


def test_magnetic_delete_rejects_foreign_track_member() -> None:
    project = _make_project()
    rejection = plan_magnetic_delete(
        timeline=project.timeline,
        main_track_id="track-v1",
        selected_clip_ids=("overlay-downstream",),
    )
    assert isinstance(rejection, MagneticPlanRejection)
    assert rejection.code is MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK


def test_move_entry_uses_exact_timeline_time() -> None:
    project = _make_project()
    plan = plan_magnetic_move(
        timeline=project.timeline,
        main_track_id="track-v1",
        primary_clip_id="clip-c",
        selected_clip_ids=("clip-c",),
        target_track_id=None,
        at=_seconds(1),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    move = next(
        operation for operation in plan if isinstance(operation, MoveClipsEdit)
    )
    assert all(isinstance(entry, MoveClipEdit) for entry in move.moves)
    by_id = {entry.clip_id: entry.at for entry in move.moves}
    assert by_id["clip-c"] == _seconds(0)
    assert by_id["clip-a"] == _seconds(2)
    assert by_id["clip-b"] == _seconds(5)


def test_magnetic_delete_commits_once_and_undoes() -> None:
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus
    from tests.app.test_track_add_remove import stage_session

    project = _make_project()
    plan = plan_magnetic_delete(
        timeline=project.timeline,
        main_track_id="track-v1",
        selected_clip_ids=("clip-b",),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    _request, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic delete")
    assert result.status is ProjectEditStatus.COMMITTED

    after = coordinator.observe().project
    assert _starts(after.timeline, "track-v1")["clip-c"] == _seconds(3)
    assert _starts(after.timeline, "track-a1")["audio-downstream"] == _seconds(3)
    assert _starts(after.timeline, "track-s1")["subtitle-downstream"] == _seconds(3)
    assert (
        _starts(after.timeline, "track-v2")["overlay-downstream"] == _seconds(7)
    )

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert _starts(restored.timeline, "track-v1")["clip-b"] == _seconds(3)
    assert _starts(restored.timeline, "track-v1")["clip-c"] == _seconds(7)
    assert (
        _starts(restored.timeline, "track-a1")["audio-downstream"] == _seconds(7)
    )


def test_empty_timeline_drop_designates_main_track_in_one_transaction() -> None:
    from movix.app import MediaDropNewTrack, TimelineEditCoordinator
    from movix.editing import ProjectEditStatus
    from tests.app.test_track_add_remove import stage_session

    project = Project.create(
        name="Empty",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=RATE,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/magnetic.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=_seconds(60),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
    )
    _request, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    from movix.app.placement import PlacementRequest
    from movix.core import ElementKind
    from movix.core._placement import PlacementComponent

    request = PlacementRequest(
        clip_id="clip-new",
        name="clip-new",
        track_id="new-v1",
        components=(
            PlacementComponent(
                "clip-new-v",
                "asset-1",
                "video-0",
                ElementKind.VIDEO,
                TimeRange(_seconds(0), _seconds(3)),
                stream_duration=_seconds(60),
            ),
        ),
        primary_element_id="clip-new-v",
    )
    result = coordinator.place(
        request=request,
        at=Time.zero(),
        new_tracks=(
            MediaDropNewTrack(track_id="new-v1", kind=TrackKind.MEDIA, name="V1"),
        ),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert after.sequence.main_media_track_id == "new-v1"

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert restored.sequence.main_media_track_id is None
    assert restored.timeline.tracks == ()


def test_magnetic_delete_of_all_main_clips_clears_tracks_in_one_transaction() -> None:
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus
    from tests.app.test_track_add_remove import stage_session

    project = Project.create(
        name="Magnetic cleanup",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=RATE,
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/magnetic.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=_seconds(60),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    for clip_id, start in (("clip-a", 0), ("clip-b", 3)):
        insert_media_clip(editor, editor.project,
            track_id="track-v1",
            asset_id="asset-1",
            stream_id="video-0",
            at=_seconds(start),
            source_range=TimeRange(_seconds(0), _seconds(3)),
            clip_id=clip_id,
        )
    editor.set_main_media_track("track-v1")

    plan = plan_magnetic_delete(
        timeline=project.timeline,
        main_track_id="track-v1",
        selected_clip_ids=("clip-a", "clip-b"),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    _request, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic delete")
    assert result.status is ProjectEditStatus.COMMITTED

    after = coordinator.observe().project
    assert after.timeline.tracks == ()
    assert after.sequence.main_media_track_id is None
    assert result.observation.history.entry_count == 1

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert [track.id for track in restored.timeline.tracks] == [
        "track-v1",
        "track-a1",
    ]
    assert restored.sequence.main_media_track_id == "track-v1"
    assert [
        item.id for item in restored.timeline.get_track("track-v1").items
    ] == ["clip-a", "clip-b"]
