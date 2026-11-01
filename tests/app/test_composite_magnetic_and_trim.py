"""Focused tests for the composite magnetic / ripple / roll editing capabilities.

These prove the capabilities that the first Timeline-consumer pass had left
short-circuited: main-Track magnetic delete/reorder/move-out/move-in, ripple
trim and roll trim now plan ordinary composite editing operations and commit
through the single ProjectSession/history owner.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app.magnetic import (
    MagneticPlanRejection,
    plan_magnetic_delete,
    plan_magnetic_move,
    magnetic_boundary,
    plan_magnetic_insert,
)
from movix.app.timeline_editing import TimelineEditCoordinator
from movix.core import (
    AudioStream,
    ClipCompositing,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import AudioElement, Clip, VideoElement
from movix.core import Project
from movix.editing import ProjectEditStatus
from movix.editing.project_edits import (
    DeleteClipEdit,
    MoveClipEdit,
    RippleTrimClipEndEdit,
    RippleTrimClipStartEdit,
    RollTrimEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.core.support import video_baseline_for

_EDIT_RATE = FrameRate(25)


def _project() -> Project:
    project = Project.create(
        name="Composite Magnetic",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-mag",
        sequence_id="sequence-mag",
        timeline_id="timeline-mag",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/camera.mov"
        ),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a",
                Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a"),
    )
    editor = project.edit_timeline("timeline-mag")
    editor.add_track(
        track_id="track-main", name="M1", kind=TrackKind.MEDIA
    )
    editor.add_track(
        track_id="track-2",
        name="M2",
        kind=TrackKind.MEDIA,
        sync_locked=True,
    )
    editor.add_track(
        track_id="track-3",
        name="M3",
        kind=TrackKind.MEDIA,
        sync_locked=False,
    )
    editor.set_main_media_track("track-main")
    for clip_id, start in (
        ("clip-a", Time.zero()),
        ("clip-b", Time.seconds(1)),
        ("clip-c", Time.seconds(2)),
    ):
        editor.insert_clip(
            "track-main",
            _clip(clip_id, start, Time.seconds(1)),
        )
    editor.insert_clip(
        "track-2",
        _clip("clip-d", Time.seconds(2), Time.seconds(1)),
    )
    editor.insert_clip(
        "track-3",
        _clip("clip-e", Time.seconds(5), Time.seconds(1)),
    )
    return project


def _clip(clip_id: str, start: Time, duration: Time) -> Clip:
    local = TimeRange(Time.zero(), duration)
    return Clip(
        id=clip_id,
        name=clip_id,
        timeline_range=TimeRange(start, duration),
        elements=(
            VideoElement(
                f"{clip_id}-v",
                "asset-1",
                "stream-v",
                TimeRange(Time.seconds(1), duration),
                local,
            ),
            AudioElement(
                f"{clip_id}-a",
                "asset-1",
                "stream-a",
                TimeRange(Time.seconds(1), duration),
                local,
            ),
        ),
        primary_element_id=f"{clip_id}-v",
        compositing=ClipCompositing(),
    )


def _starts(project: Project) -> dict[str, Time | None]:
    result: dict[str, Time | None] = {}
    for track in project.timeline.tracks:
        for item in track.items:
            result[item.id] = item.timeline_range.start
    return result


def test_composite_magnetic_delete_compacts_main_and_sync_locked() -> None:
    project = _project()
    plan = plan_magnetic_delete(
        timeline=project.timeline,
        main_track_id="track-main",
        selected_clip_ids=("clip-b",),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    assert plan[0] == DeleteClipEdit("clip-b")
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic delete")
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe().project
    # A stays, C closes the gap, sync-locked D shifts left by 1s.
    assert _starts(after) == {
        "clip-a": Time.zero(),
        "clip-c": Time.seconds(1),
        "clip-d": Time.seconds(1),
        "clip-e": Time.seconds(5),
    }
    assert len(after.timeline.get_track("track-main").items) == 2


def test_composite_magnetic_reorder_inserts_at_the_boundary() -> None:
    project = _project()
    plan = plan_magnetic_move(
        timeline=project.timeline,
        main_track_id="track-main",
        primary_clip_id="clip-c",
        selected_clip_ids=("clip-c",),
        target_track_id="track-main",
        at=Time.zero(),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic reorder")
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe().project
    assert _starts(after) == {
        "clip-c": Time.zero(),
        "clip-a": Time.seconds(1),
        "clip-b": Time.seconds(2),
        "clip-d": Time.seconds(2),
        "clip-e": Time.seconds(5),
    }


def test_composite_magnetic_move_out_keeps_target_exact() -> None:
    project = _project()
    plan = plan_magnetic_move(
        timeline=project.timeline,
        main_track_id="track-main",
        primary_clip_id="clip-b",
        selected_clip_ids=("clip-b",),
        target_track_id="track-3",
        at=Time.seconds(8),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move out")
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe().project
    assert _starts(after) == {
        "clip-a": Time.zero(),
        "clip-c": Time.seconds(1),
        "clip-d": Time.seconds(2),
        "clip-e": Time.seconds(5),
        "clip-b": Time.seconds(8),
    }
    assert after.timeline.find_track_for_clip("clip-b").id == "track-3"


def test_composite_magnetic_move_in_shifts_main_downstream() -> None:
    project = _project()
    plan = plan_magnetic_move(
        timeline=project.timeline,
        main_track_id="track-main",
        primary_clip_id="clip-e",
        selected_clip_ids=("clip-e",),
        target_track_id="track-main",
        at=Time.zero(),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move in")
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe().project
    assert _starts(after) == {
        "clip-e": Time.zero(),
        "clip-a": Time.seconds(1),
        "clip-b": Time.seconds(2),
        "clip-c": Time.seconds(3),
        "clip-d": Time.seconds(2),
    }


def test_composite_ripple_trim_end_shifts_downstream_tracks() -> None:
    project = _project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(
        RippleTrimClipEndEdit("clip-a", Time.frames(35, _EDIT_RATE)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe().project
    # clip-a grows by 0.5s; B/C on main and sync-locked D all shift right.
    assert _starts(after) == {
        "clip-a": Time.zero(),
        "clip-b": Time.frames(35, _EDIT_RATE),
        "clip-c": Time.frames(60, _EDIT_RATE),
        "clip-d": Time.frames(60, _EDIT_RATE),
        "clip-e": Time.seconds(5),
    }


def test_composite_ripple_trim_start_keeps_the_container_start() -> None:
    project = _project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(
        RippleTrimClipStartEdit("clip-b", Time.frames(35, _EDIT_RATE)),
        name="Ripple trim start",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe().project
    # The container start stays flush; content in-point advances and the tail
    # plus downstream content shift left to close the head.
    assert after.timeline.get_clip("clip-b").timeline_range.start == Time.seconds(1)
    assert after.timeline.get_clip("clip-c").timeline_range.start == Time.frames(
        40, _EDIT_RATE
    )


def test_composite_roll_trim_moves_the_shared_seam() -> None:
    project = _project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(
        RollTrimEdit("clip-a", Time.frames(10, _EDIT_RATE)),
        name="Roll trim",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe().project
    assert after.timeline.get_clip("clip-a").timeline_range.end == Time.frames(
        35, _EDIT_RATE
    )
    assert after.timeline.get_clip("clip-b").timeline_range.start == Time.frames(
        35, _EDIT_RATE
    )
    assert after.timeline.get_clip("clip-c").timeline_range.start == Time.seconds(2)


@pytest.mark.parametrize("target_id", ["track-main", "track-2"])
def test_move_and_drop_pack_the_same_gapped_target(target_id: str) -> None:
    from movix.app.placement import PlacementRequest
    from movix.core import ElementKind
    from movix.core._placement import PlacementComponent

    project = _project()
    editor = project.edit_timeline(project.timeline.id)
    for item in tuple(project.timeline.get_track(target_id).items):
        editor.remove_clip(item.id)
    editor.insert_clip(target_id, _clip("head", Time.zero(), Time.seconds(1)))
    editor.insert_clip(target_id, _clip("tail", Time.seconds(5), Time.seconds(1)))
    editor.insert_clip("track-3", _clip("source-tail", Time.seconds(6), Time.seconds(1)))
    boundary = magnetic_boundary(
        timeline=project.timeline, main_track_id=target_id, at=Time.seconds(5)
    )
    assert boundary == Time.seconds(1)
    assert plan_magnetic_insert(
        timeline=project.timeline, track_id=target_id,
        at=boundary, duration=Time.seconds(1),
    ) == (MoveClipEdit("tail", target_id, Time.seconds(2)),)

    _, drop_session = stage_session(project=project)
    drop = TimelineEditCoordinator(project_session=drop_session)
    request = PlacementRequest(
        clip_id="new", name="new", track_id=target_id,
        components=(PlacementComponent(
            "new-v", "asset-1", "stream-v", ElementKind.VIDEO,
            TimeRange(Time.zero(), Time.seconds(1)),
            stream_duration=Time.seconds(20),
        ),),
        primary_element_id="new-v",
    )
    assert drop.place(request=request, at=boundary, magnetic=True).status is (
        ProjectEditStatus.COMMITTED
    )
    _, move_session = stage_session(project=project)
    move = TimelineEditCoordinator(project_session=move_session)
    plan = plan_magnetic_move(
        timeline=project.timeline, main_track_id="track-main",
        magnetic_track_ids=frozenset((target_id, "track-3")),
        primary_clip_id="clip-e", selected_clip_ids=("clip-e",),
        target_track_id=target_id, at=Time.seconds(5),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    assert move.execute(*plan, name="Drag move").status is ProjectEditStatus.COMMITTED
    for session, inserted in ((drop_session, "new"), (move_session, "clip-e")):
        starts = _starts(session.observe().project)
        assert (starts["head"], starts[inserted], starts["tail"]) == (
            Time.zero(), Time.seconds(1), Time.seconds(2)
        )
        assert session.observe().editing.history.entry_count == 1
    assert _starts(move_session.observe().project)["source-tail"] == Time.seconds(5)
    assert _starts(drop_session.observe().project)["source-tail"] == Time.seconds(6)
