"""Focused app tests for cross-Track magnetic Move (``TE-REQ-104``).

These pin the single app magnetic planner on the cross-Track cases added by
the ``TE-SC-037``-``TE-SC-039`` scenarios: moving out of the main video Track
compacts the source and places the run exactly, moving into the main Track
inserts at the nearest main boundary and pushes participating content, linked
companions stay on their own Track, a ``sync_locked`` target is only shifted
once, and unsupported selections or locked/colliding layouts are rejected with
no partial commit.
"""

from __future__ import annotations

from fractions import Fraction

from movix.app.magnetic import (
    MagneticPlanCode,
    MagneticPlanRejection,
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
from movix.editing import MoveClipEdit, MoveClipsEdit


RATE = FrameRate(30, 1)


def _seconds(value: int) -> Time:
    return Time.frames(value * 30, RATE)


def _project(*, v2_sync_locked: bool = False, main_clips: bool = True) -> Project:
    project = Project.create(
        name="Cross Track Magnetic",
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
            "/media/cross-track.mov",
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
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.add_track(name="S1", kind=TrackKind.SUBTITLE, track_id="track-s1")
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2")
    editor.set_track_sync_lock("track-v2", v2_sync_locked)
    if main_clips:
        for clip_id, start, duration in (
            ("clip-a", 0, 3),
            ("clip-b", 3, 4),
            ("clip-c", 7, 2),
        ):
            editor.insert_media_clip(
                track_id="track-v1",
                asset_id="asset-1",
                stream_id="video-0",
                at=_seconds(start),
                source_range=TimeRange(_seconds(0), _seconds(duration)),
                clip_id=clip_id,
            )
    editor.insert_media_clip(
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=_seconds(7),
        source_range=TimeRange(_seconds(0), _seconds(2)),
        clip_id="audio-downstream",
    )
    editor.insert_text_clip(
        track_id="track-s1",
        text="subtitle",
        timeline_range=TimeRange(_seconds(7), _seconds(2)),
        clip_id="subtitle-downstream",
    )
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(7),
        source_range=TimeRange(_seconds(0), _seconds(2)),
        clip_id="overlay-downstream",
    )
    return project


def _linked_project(*, video_track_id: str) -> Project:
    project = _project(main_clips=video_track_id != "track-v1")
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_linked_av_clips(
        video_track_id=video_track_id,
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=_seconds(0),
        asset_source_range=TimeRange(_seconds(0), _seconds(2)),
        video_clip_id="linked-video",
        audio_clip_id="linked-audio",
        link_id="link-1",
    )
    return project


def _plan_move(
    project: Project,
    *,
    primary_clip_id: str,
    selected_clip_ids: tuple[str, ...],
    target_track_id: str,
    at: Time,
):
    return plan_magnetic_move(
        timeline=project.timeline,
        main_track_id="track-v1",
        primary_clip_id=primary_clip_id,
        selected_clip_ids=selected_clip_ids,
        target_track_id=target_track_id,
        at=at,
    )


def _moves(plan) -> dict[str, MoveClipEdit]:
    assert not isinstance(plan, MagneticPlanRejection)
    batch = next(
        operation for operation in plan if isinstance(operation, MoveClipsEdit)
    )
    return {entry.clip_id: entry for entry in batch.moves}


def _starts(project: Project, track_id: str) -> dict[str, Time]:
    return {
        item.id: item.timeline_range.start
        for item in project.timeline.get_track(track_id).items
    }


def _stage(project: Project):
    from tests.app.test_track_add_remove import stage_session

    request, session = stage_session(project=project)
    return request, session


def test_move_out_compacts_source_and_places_exactly() -> None:
    project = _project()
    plan = _plan_move(
        project,
        primary_clip_id="clip-b",
        selected_clip_ids=("clip-b",),
        target_track_id="track-v2",
        at=_seconds(10),
    )
    entries = _moves(plan)
    assert entries["clip-b"].new_start == _seconds(10)
    assert entries["clip-b"].target_track_id == "track-v2"
    assert entries["clip-c"].new_start == _seconds(3)
    assert entries["audio-downstream"].new_start == _seconds(3)
    assert entries["subtitle-downstream"].new_start == _seconds(3)
    # A sync_locked=False target lane keeps its absolute time.
    assert "overlay-downstream" not in entries

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move out")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert _starts(after, "track-v2")["clip-b"] == _seconds(10)
    assert _starts(after, "track-v1")["clip-c"] == _seconds(3)
    assert _starts(after, "track-a1")["audio-downstream"] == _seconds(3)
    assert _starts(after, "track-s1")["subtitle-downstream"] == _seconds(3)
    assert _starts(after, "track-v2")["overlay-downstream"] == _seconds(7)
    assert session.observe().editing.history.entry_count == 1

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert _starts(restored, "track-v1")["clip-b"] == _seconds(3)
    assert _starts(restored, "track-v2")["overlay-downstream"] == _seconds(7)
    assert "clip-b" not in _starts(restored, "track-v2")


def test_move_in_inserts_at_boundary_and_pushes() -> None:
    project = _project()
    plan = _plan_move(
        project,
        primary_clip_id="overlay-downstream",
        selected_clip_ids=("overlay-downstream",),
        target_track_id="track-v1",
        at=_seconds(3) + Time.frames(15, RATE),
    )
    entries = _moves(plan)
    assert entries["overlay-downstream"].new_start == _seconds(3)
    assert entries["overlay-downstream"].target_track_id == "track-v1"
    assert entries["clip-b"].new_start == _seconds(5)
    assert entries["clip-c"].new_start == _seconds(9)
    assert entries["audio-downstream"].new_start == _seconds(9)
    assert entries["subtitle-downstream"].new_start == _seconds(9)

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move in")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert tuple(_starts(after, "track-v1")) == (
        "clip-a",
        "overlay-downstream",
        "clip-b",
        "clip-c",
    )
    assert _starts(after, "track-v1")["overlay-downstream"] == _seconds(3)
    assert _starts(after, "track-a1")["audio-downstream"] == _seconds(9)
    assert session.observe().editing.history.entry_count == 1


def test_move_out_target_lane_participates_in_sync_lock() -> None:
    project = _project(v2_sync_locked=True)
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(9),
        source_range=TimeRange(_seconds(0), _seconds(2)),
        clip_id="overlay-tail",
    )
    plan = _plan_move(
        project,
        primary_clip_id="clip-a",
        selected_clip_ids=("clip-a",),
        target_track_id="track-v2",
        at=_seconds(10),
    )
    entries = _moves(plan)
    assert entries["clip-a"].new_start == _seconds(10)
    # The sync-locked destination lane compacts exactly once; the moved run is
    # excluded from that shift.
    assert entries["overlay-downstream"].new_start == _seconds(4)
    assert entries["overlay-tail"].new_start == _seconds(6)
    assert entries["clip-b"].new_start == _seconds(0)
    assert entries["clip-c"].new_start == _seconds(4)
    assert entries["audio-downstream"].new_start == _seconds(4)
    assert entries["subtitle-downstream"].new_start == _seconds(4)


def test_move_out_candidate_validates_the_compacted_final_state() -> None:
    from movix.app import TimelineEditCoordinator

    project = _project(v2_sync_locked=True)
    _, session = _stage(project)
    coordinator = TimelineEditCoordinator(project_session=session)
    observation = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-a",
        ("clip-a",),
        expected=observation.editing.version,
    )
    assert plan is not None

    legal = coordinator._batch_move_candidate_at(
        plan,
        target_track_id="track-v2",
        new_start=_seconds(0),
        expected=observation.editing.version,
        magnetic_main_track_id="track-v1",
    )
    # V2 compacts overlay-downstream to [4,6); a 3s primary fits before it.
    assert legal is not None
    assert legal.blocker is None

    blocked = coordinator._batch_move_candidate_at(
        plan,
        target_track_id="track-v2",
        new_start=_seconds(5),
        expected=observation.editing.version,
        magnetic_main_track_id="track-v1",
    )
    # The exact pointer time overlaps the compacted overlay range; the
    # candidate is a structured rejection, never a snap to the nearest gap.
    assert blocked is not None
    assert blocked.blocker == "clip_overlap"


def test_linked_pair_move_out_keeps_companion_on_its_track() -> None:
    project = _linked_project(video_track_id="track-v1")
    plan = _plan_move(
        project,
        primary_clip_id="linked-video",
        selected_clip_ids=("linked-video",),
        target_track_id="track-v2",
        at=_seconds(10),
    )
    entries = _moves(plan)
    assert entries["linked-video"].new_start == _seconds(10)
    assert entries["linked-video"].target_track_id == "track-v2"
    assert entries["linked-audio"].new_start == _seconds(10)
    assert entries["linked-audio"].target_track_id is None
    assert entries["audio-downstream"].new_start == _seconds(5)
    assert entries["subtitle-downstream"].new_start == _seconds(5)

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic linked move out")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    video = after.timeline.get_item("linked-video")
    audio = after.timeline.get_item("linked-audio")
    assert video.timeline_range == audio.timeline_range
    assert after.timeline.find_av_clip_link_for_clip("linked-video") is not None
    # ``TE-REQ-124``: the source main video Track became empty, so the same
    # Move transaction removed it and cleared the main identity.
    assert all(track.id != "track-v1" for track in after.timeline.tracks)
    assert after.sequence.main_video_track_id is None
    assert _starts(after, "track-a1")["linked-audio"] == _seconds(10)
    assert session.observe().editing.history.entry_count == 1

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert tuple(track.id for track in restored.timeline.tracks) == (
        "track-v1",
        "track-a1",
        "track-s1",
        "track-v2",
    )
    assert _starts(restored, "track-v1")["linked-video"] == _seconds(0)
    assert _starts(restored, "track-a1")["linked-audio"] == _seconds(0)


def test_linked_pair_move_in_inserts_at_boundary() -> None:
    project = _linked_project(video_track_id="track-v2")
    plan = _plan_move(
        project,
        primary_clip_id="linked-video",
        selected_clip_ids=("linked-video",),
        target_track_id="track-v1",
        at=_seconds(3) + Time.frames(15, RATE),
    )
    entries = _moves(plan)
    assert entries["linked-video"].new_start == _seconds(3)
    assert entries["linked-video"].target_track_id == "track-v1"
    assert entries["linked-audio"].new_start == _seconds(3)
    assert entries["linked-audio"].target_track_id is None
    assert entries["clip-b"].new_start == _seconds(5)
    assert entries["clip-c"].new_start == _seconds(9)

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic linked move in")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    video = after.timeline.get_item("linked-video")
    audio = after.timeline.get_item("linked-audio")
    assert video.timeline_range == audio.timeline_range
    assert after.timeline.find_av_clip_link_for_clip("linked-video") is not None
    assert _starts(after, "track-v1")["linked-video"] == _seconds(3)


def test_mixed_and_non_contiguous_selections_are_rejected() -> None:
    project = _project()
    mixed = _plan_move(
        project,
        primary_clip_id="clip-b",
        selected_clip_ids=("clip-b", "overlay-downstream"),
        target_track_id="track-v2",
        at=_seconds(0),
    )
    assert isinstance(mixed, MagneticPlanRejection)
    assert mixed.code is MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK

    non_contiguous = _plan_move(
        project,
        primary_clip_id="clip-a",
        selected_clip_ids=("clip-a", "clip-c"),
        target_track_id="track-v2",
        at=_seconds(0),
    )
    assert isinstance(non_contiguous, MagneticPlanRejection)
    assert non_contiguous.code is MagneticPlanCode.SELECTION_NOT_CONTIGUOUS

    non_magnetic = _plan_move(
        project,
        primary_clip_id="overlay-downstream",
        selected_clip_ids=("overlay-downstream",),
        target_track_id="track-v2",
        at=_seconds(0),
    )
    assert isinstance(non_magnetic, MagneticPlanRejection)
    assert non_magnetic.code is MagneticPlanCode.MOVE_NOT_MAGNETIC


def test_locked_participating_track_rejects_without_partial_commit() -> None:
    project = _project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_track_lock("track-a1", True)
    plan = _plan_move(
        project,
        primary_clip_id="clip-b",
        selected_clip_ids=("clip-b",),
        target_track_id="track-v2",
        at=_seconds(10),
    )
    assert not isinstance(plan, MagneticPlanRejection)

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move locked")
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == 0
    after = coordinator.observe().project
    assert _starts(after, "track-v1")["clip-b"] == _seconds(3)
    assert _starts(after, "track-a1")["audio-downstream"] == _seconds(7)


def test_target_collision_rejects_without_partial_commit() -> None:
    project = _project()
    plan = _plan_move(
        project,
        primary_clip_id="clip-b",
        selected_clip_ids=("clip-b",),
        target_track_id="track-v2",
        at=_seconds(8),
    )
    assert not isinstance(plan, MagneticPlanRejection)

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move collision")
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == 0
    after = coordinator.observe().project
    assert _starts(after, "track-v1")["clip-b"] == _seconds(3)
    assert _starts(after, "track-v2")["overlay-downstream"] == _seconds(7)


def test_contiguous_run_reorder_preserves_internal_offsets() -> None:
    project = _project()
    plan = plan_magnetic_move(
        timeline=project.timeline,
        main_track_id="track-v1",
        primary_clip_id="clip-a",
        selected_clip_ids=("clip-a", "clip-b"),
        target_track_id="track-v1",
        at=_seconds(9),
    )
    entries = _moves(plan)
    # The run keeps its internal order and offsets after the removed slot.
    assert entries["clip-c"].new_start == _seconds(0)
    assert entries["clip-a"].new_start == _seconds(2)
    assert entries["clip-b"].new_start == _seconds(5)


def test_contiguous_run_move_out_preserves_internal_offsets() -> None:
    project = _project()
    plan = plan_magnetic_move(
        timeline=project.timeline,
        main_track_id="track-v1",
        primary_clip_id="clip-a",
        selected_clip_ids=("clip-a", "clip-b"),
        target_track_id="track-v2",
        at=_seconds(10),
    )
    entries = _moves(plan)
    assert entries["clip-a"].new_start == _seconds(10)
    assert entries["clip-a"].target_track_id == "track-v2"
    assert entries["clip-b"].new_start == _seconds(13)
    assert entries["clip-b"].target_track_id is None
    assert entries["clip-c"].new_start == _seconds(0)


def test_move_in_keeps_non_sync_locked_source_clip_exactly() -> None:
    """``TE-REQ-104``: a plain (non-sync-locked) source Track leaves a gap.

    Moving the earlier of two Clips on a secondary Video Track into the main
    Track must not relocate the Clip that stays behind when that Track does not
    participate in the sync rule, and the source Track must survive because it
    still holds content.
    """

    project = _project(v2_sync_locked=False)
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(3),
        source_range=TimeRange(_seconds(0), _seconds(4)),
        clip_id="source-b",
    )
    plan = _plan_move(
        project,
        primary_clip_id="source-b",
        selected_clip_ids=("source-b",),
        target_track_id="track-v1",
        at=_seconds(3),
    )
    entries = _moves(plan)
    assert entries["source-b"].new_start == _seconds(3)
    assert entries["source-b"].target_track_id == "track-v1"
    # ``sync_locked=False`` keeps the remaining source Clip at its exact time;
    # it is never compacted to fill the gap the moved Clip leaves behind.
    assert "overlay-downstream" not in entries

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move in")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert _starts(after, "track-v1")["source-b"] == _seconds(3)
    assert _starts(after, "track-v2")["overlay-downstream"] == _seconds(7)
    # The source Track still holds a Clip, so ``TE-REQ-124`` must keep it.
    assert "track-v2" in {
        track.id for track in after.timeline.tracks
    }
    assert session.observe().editing.history.entry_count == 1


def test_move_in_shifts_sync_locked_source_track_by_insert_span() -> None:
    """``TE-REQ-101``/``TE-REQ-104``/§21.7: a sync-locked source Track shifts.

    The insert ripple participates every ``sync_locked=True`` Track, including
    the Track the moved Clip left, so its downstream Clip moves right by the
    insertion span. This pins the contract behaviour instead of treating the
    move as if it compacted the source.
    """

    project = _project(v2_sync_locked=True)
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(3),
        source_range=TimeRange(_seconds(0), _seconds(4)),
        clip_id="source-b",
    )
    plan = _plan_move(
        project,
        primary_clip_id="source-b",
        selected_clip_ids=("source-b",),
        target_track_id="track-v1",
        at=_seconds(3),
    )
    entries = _moves(plan)
    assert entries["source-b"].target_track_id == "track-v1"
    assert entries["source-b"].new_start == _seconds(3)
    # Insertion span is the moved Clip's duration; every participating Track
    # downstream of the boundary shifts by it exactly once.
    assert entries["overlay-downstream"].new_start == _seconds(11)
    assert entries["clip-b"].new_start == _seconds(7)
    assert entries["clip-c"].new_start == _seconds(11)

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move in")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert _starts(after, "track-v2")["overlay-downstream"] == _seconds(11)
    assert "track-v2" in {track.id for track in after.timeline.tracks}


def test_identity_reorder_is_submitted_so_the_session_reports_no_op() -> None:
    """``TE-REQ-104``/``TE-REQ-109``: a no-op magnetic reorder keeps a real id.

    Dragging a main-Track Clip onto the boundary it already occupies must not
    crash or commit. The planner keeps the identity move so the single editing
    transaction owner can return ``NO_OP`` with a real transaction id instead of
    the caller fabricating an empty result.
    """

    project = _project()
    plan = plan_magnetic_move(
        timeline=project.timeline,
        main_track_id="track-v1",
        primary_clip_id="clip-b",
        selected_clip_ids=("clip-b",),
        target_track_id="track-v1",
        at=_seconds(7),
    )
    entries = _moves(plan)
    # The nearest main boundary is the run's own end; the planner maps it back
    # onto the run's start, so the primary stays exactly where it is and no
    # downstream participant needs an entry.
    assert entries["clip-b"].new_start == _seconds(3)
    assert set(entries) == {"clip-b"}

    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    _, session = _stage(project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()
    result = coordinator.execute(*plan, name="Magnetic identity reorder")
    assert result.status is ProjectEditStatus.NO_OP
    assert result.transaction_id is not None
    after = coordinator.observe()
    assert after.editing.history.entry_count == 0
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty is False
