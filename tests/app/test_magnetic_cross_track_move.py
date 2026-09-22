"""Focused app tests for cross-Track magnetic Move (``TE-REQ-104``).

These pin the single app magnetic planner on the cross-Track cases added by
the ``TE-SC-037``-``TE-SC-039`` scenarios: moving out of the main video Track
compacts the source and places the run exactly, moving into the main Track
inserts at the nearest main boundary and pushes participating content, a moved
linked pair keeps its identity by sending the Audio companion to the target
Video Track's really paired Audio Track, a ``sync_locked`` target is only
shifted once, and unsupported selections or locked/colliding layouts are
rejected with no partial commit.
"""

from __future__ import annotations
from tests.core.support import insert_av_clip, insert_media_clip, insert_subtitle_clip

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


def _base_project() -> Project:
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
    return project


def _project(*, v2_sync_locked: bool = False, main_clips: bool = True) -> Project:
    project = _base_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    editor.add_track(name="S1", kind=TrackKind.SUBTITLE, track_id="track-s1")
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.set_track_sync_locked("track-v2", v2_sync_locked)
    if main_clips:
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
    insert_media_clip(editor, editor.project,
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=_seconds(7),
        source_range=TimeRange(_seconds(0), _seconds(2)),
        clip_id="audio-downstream",
    )
    insert_subtitle_clip(editor,
        track_id="track-s1",
        text="subtitle",
        timeline_range=TimeRange(_seconds(7), _seconds(2)),
        clip_id="subtitle-downstream",
    )
    insert_media_clip(editor, editor.project,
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
    insert_av_clip(editor,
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


def _insert_pair(
    editor,
    *,
    video_track_id: str,
    audio_track_id: str,
    at: int,
    duration: int,
    video_clip_id: str,
    audio_clip_id: str,
    link_id: str,
) -> None:
    insert_av_clip(editor,
        video_track_id=video_track_id,
        audio_track_id=audio_track_id,
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=_seconds(at),
        asset_source_range=TimeRange(_seconds(0), _seconds(duration)),
        video_clip_id=video_clip_id,
        audio_clip_id=audio_clip_id,
        link_id=link_id,
    )


def _paired_main_project(*, downstream: bool = True) -> Project:
    """``test01.movix``-like topology for the linked move-out regression.

    ``V1``/``A1`` is the main pair; ``V2``/``A2`` and ``V3``/``A3`` are real
    secondary pairs whose Video Clips are linked to companions on their own
    Audio Track. The app resolves the target companion from that live
    ``AVClipLink`` relation instead of guessing from track order or position.
    """

    project = _base_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.add_track(name="A2", kind=TrackKind.MEDIA, track_id="track-a2")
    editor.add_track(name="V3", kind=TrackKind.MEDIA, track_id="track-v3")
    editor.add_track(name="A3", kind=TrackKind.MEDIA, track_id="track-a3")
    editor.set_main_media_track("track-v1")
    _insert_pair(
        editor,
        video_track_id="track-v1",
        audio_track_id="track-a1",
        at=0,
        duration=3,
        video_clip_id="main-head-video",
        audio_clip_id="main-head-audio",
        link_id="head-link",
    )
    if downstream:
        _insert_pair(
            editor,
            video_track_id="track-v1",
            audio_track_id="track-a1",
            at=3,
            duration=4,
            video_clip_id="main-tail-video",
            audio_clip_id="main-tail-audio",
            link_id="tail-link",
        )
    _insert_pair(
        editor,
        video_track_id="track-v2",
        audio_track_id="track-a2",
        at=20,
        duration=2,
        video_clip_id="v2-video",
        audio_clip_id="v2-audio",
        link_id="v2-link",
    )
    _insert_pair(
        editor,
        video_track_id="track-v3",
        audio_track_id="track-a3",
        at=20,
        duration=2,
        video_clip_id="v3-video",
        audio_clip_id="v3-audio",
        link_id="v3-link",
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


def test_move_out_compacts_only_main_source_and_places_exactly() -> None:
    project = _project()
    plan = _plan_move(
        project,
        primary_clip_id="clip-b",
        selected_clip_ids=("clip-b",),
        target_track_id="track-v2",
        at=_seconds(10),
    )
    entries = _moves(plan)
    assert entries["clip-b"].at == _seconds(10)
    assert entries["clip-b"].target_track_id == "track-v2"
    assert entries["clip-c"].at == _seconds(3)
    assert "audio-downstream" not in entries
    assert "subtitle-downstream" not in entries
    # The target and unrelated Tracks keep their absolute times regardless of
    # sync lock.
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
    assert _starts(after, "track-a1")["audio-downstream"] == _seconds(7)
    assert _starts(after, "track-s1")["subtitle-downstream"] == _seconds(7)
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
    assert entries["overlay-downstream"].at == _seconds(3)
    assert entries["overlay-downstream"].target_track_id == "track-v1"
    assert entries["clip-b"].at == _seconds(5)
    assert entries["clip-c"].at == _seconds(9)
    assert "audio-downstream" not in entries
    assert "subtitle-downstream" not in entries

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
    assert _starts(after, "track-a1")["audio-downstream"] == _seconds(7)
    assert session.observe().editing.history.entry_count == 1


def test_move_out_preserves_sync_locked_target_content() -> None:
    project = _project(v2_sync_locked=True)
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(editor, editor.project,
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
    assert entries["clip-a"].at == _seconds(10)
    assert "overlay-downstream" not in entries
    assert "overlay-tail" not in entries
    assert entries["clip-b"].at == _seconds(0)
    assert entries["clip-c"].at == _seconds(4)
    assert "audio-downstream" not in entries
    assert "subtitle-downstream" not in entries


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
    # V2 remains at [7,9); a 3s primary fits before it.
    assert legal is not None
    assert legal.blocker is None

    blocked = coordinator._batch_move_candidate_at(
        plan,
        target_track_id="track-v2",
        new_start=_seconds(5),
        expected=observation.editing.version,
        magnetic_main_track_id="track-v1",
    )
    # The exact pointer time overlaps the unchanged overlay range; the
    # candidate is a structured rejection, never a snap to the nearest gap.
    assert blocked is not None
    assert blocked.blocker == "clip_overlap"


def test_linked_main_clip_move_out_moves_the_whole_clip() -> None:
    """Moving the first main Clip to V3 moves its Audio Element with it."""

    project = _paired_main_project()
    plan = _plan_move(
        project,
        primary_clip_id="main-head-video",
        selected_clip_ids=("main-head-video",),
        target_track_id="track-v3",
        at=_seconds(0),
    )
    entries = _moves(plan)
    assert entries["main-head-video"].at == _seconds(0)
    assert entries["main-head-video"].target_track_id == "track-v3"
    assert "main-head-audio" not in entries
    assert entries["main-tail-video"].at == _seconds(0)
    assert entries["main-tail-video"].target_track_id == "track-v1"
    assert "v2-video" not in entries
    assert "v3-video" not in entries

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic linked move out")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    moved = after.timeline.get_clip("main-head-video")
    assert moved.timeline_range == TimeRange(_seconds(0), _seconds(3))
    assert len(moved.elements) == 2
    assert _starts(after, "track-v3") == {
        "main-head-video": _seconds(0),
        "v3-video": _seconds(20),
    }
    assert _starts(after, "track-v2") == {"v2-video": _seconds(20)}
    assert _starts(after, "track-v1") == {"main-tail-video": _seconds(0)}
    assert after.sequence.main_media_track_id == "track-v1"
    assert session.observe().editing.history.entry_count == 1

    undo = session.editing.undo(expected=session.editing.observe().version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project
    assert _starts(restored, "track-v1")["main-head-video"] == _seconds(0)
    assert _starts(restored, "track-v3") == {"v3-video": _seconds(20)}


def test_linked_main_clip_round_trip_restores_main_layout() -> None:
    """A composite linked Clip returns from V3 to the established V1 lane."""

    project = _paired_main_project()
    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    move_out = _plan_move(
        project,
        primary_clip_id="main-head-video",
        selected_clip_ids=("main-head-video",),
        target_track_id="track-v3",
        at=_seconds(0),
    )
    assert coordinator.execute(*move_out, name="Move linked clip out").status is (
        ProjectEditStatus.COMMITTED
    )

    moved = coordinator.observe().project
    move_back = _plan_move(
        moved,
        primary_clip_id="main-head-video",
        selected_clip_ids=("main-head-video",),
        target_track_id="track-v1",
        at=_seconds(0),
    )
    entries = _moves(move_back)
    assert entries["main-head-video"].target_track_id == "track-v1"
    assert entries["main-head-video"].at == _seconds(0)
    assert entries["main-tail-video"].at == _seconds(3)

    assert coordinator.execute(*move_back, name="Return linked clip").status is (
        ProjectEditStatus.COMMITTED
    )
    returned = coordinator.observe().project
    assert _starts(returned, "track-v1") == {
        "main-head-video": _seconds(0),
        "main-tail-video": _seconds(3),
    }
    assert _starts(returned, "track-v3") == {"v3-video": _seconds(20)}
    assert len(returned.timeline.get_clip("main-head-video").elements) == 2
    assert session.observe().editing.history.entry_count == 2


def test_linked_main_clip_move_out_empties_source_and_clears_main_identity() -> None:
    """The moved Clip leaves no empty source Track behind (``TE-REQ-124``)."""

    project = _paired_main_project(downstream=False)
    plan = _plan_move(
        project,
        primary_clip_id="main-head-video",
        selected_clip_ids=("main-head-video",),
        target_track_id="track-v3",
        at=_seconds(0),
    )
    entries = _moves(plan)
    assert entries["main-head-video"].target_track_id == "track-v3"

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic linked move out")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert all(track.id != "track-v1" for track in after.timeline.tracks)
    assert after.sequence.main_media_track_id is None
    assert _starts(after, "track-v3") == {
        "main-head-video": _seconds(0),
        "v3-video": _seconds(20),
    }
    assert session.observe().editing.history.entry_count == 1


def test_linked_clip_move_out_is_allowed_without_a_companion_track() -> None:
    """A composite linked Clip needs no companion Track to move out."""

    project = _linked_project(video_track_id="track-v1")
    plan = _plan_move(
        project,
        primary_clip_id="linked-video",
        selected_clip_ids=("linked-video",),
        target_track_id="track-v2",
        at=_seconds(10),
    )
    assert not isinstance(plan, MagneticPlanRejection)
    entries = _moves(plan)
    assert entries["linked-video"].target_track_id == "track-v2"
    assert entries["linked-video"].at == _seconds(10)


def test_linked_clip_move_out_to_locked_target_is_refused() -> None:
    """A locked target Track rejects the whole Move atomically."""

    project = _paired_main_project()
    project.edit_timeline(project.timeline.id).set_track_locked("track-v3", True)
    plan = _plan_move(
        project,
        primary_clip_id="main-head-video",
        selected_clip_ids=("main-head-video",),
        target_track_id="track-v3",
        at=_seconds(0),
    )
    assert not isinstance(plan, MagneticPlanRejection)

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move locked target")
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == 0
    after = coordinator.observe().project
    assert _starts(after, "track-v1")["main-head-video"] == _seconds(0)
    assert _starts(after, "track-v3") == {"v3-video": _seconds(20)}


def test_linked_clip_move_out_to_occupied_target_rejects() -> None:
    """A final-state collision rejects instead of overwriting."""

    project = _paired_main_project()
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(editor, editor.project,
        track_id="track-v3",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(0),
        source_range=TimeRange(_seconds(0), _seconds(3)),
        clip_id="v3-obstacle",
    )
    plan = _plan_move(
        project,
        primary_clip_id="main-head-video",
        selected_clip_ids=("main-head-video",),
        target_track_id="track-v3",
        at=_seconds(0),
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
    assert _starts(after, "track-v1")["main-head-video"] == _seconds(0)
    assert _starts(after, "track-v3")["v3-obstacle"] == _seconds(0)


def test_move_out_shifts_downstream_main_only() -> None:
    project = _project()
    plan = _plan_move(
        project,
        primary_clip_id="clip-a",
        selected_clip_ids=("clip-a",),
        target_track_id="track-v2",
        at=_seconds(10),
    )
    entries = _moves(plan)

    assert entries["clip-b"].at == _seconds(0)
    assert entries["clip-c"].at == _seconds(4)
    # Independent tracks keep absolute time; there is no companion to follow.
    assert "audio-downstream" not in entries
    assert "subtitle-downstream" not in entries
    assert "overlay-downstream" not in entries

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Compact main Track move out")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project.timeline
    assert after.get_clip("audio-downstream").timeline_range.start == (
        _seconds(7)
    )
    assert after.get_clip("subtitle-downstream").timeline_range.start == (
        _seconds(7)
    )
    assert after.get_clip("overlay-downstream").timeline_range.start == (
        _seconds(7)
    )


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
    assert entries["linked-video"].at == _seconds(3)
    assert entries["linked-video"].target_track_id == "track-v1"
    assert "linked-audio" not in entries
    assert entries["clip-b"].at == _seconds(5)
    assert entries["clip-c"].at == _seconds(9)

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic linked move in")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    moved = after.timeline.get_clip("linked-video")
    assert len(moved.elements) == 2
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


def test_locked_unrelated_track_does_not_block_main_move_out() -> None:
    project = _project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_track_locked("track-a1", True)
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
    result = coordinator.execute(*plan, name="Magnetic move ignores lock")
    assert result.status is ProjectEditStatus.COMMITTED
    assert session.observe().editing.history.entry_count == 1
    after = coordinator.observe().project
    assert _starts(after, "track-v1")["clip-c"] == _seconds(3)
    assert _starts(after, "track-a1")["audio-downstream"] == _seconds(7)


def test_locked_source_track_rejects_without_partial_commit() -> None:
    project = _paired_main_project()
    project.edit_timeline(project.timeline.id).set_track_locked("track-v1", True)
    plan = _plan_move(
        project,
        primary_clip_id="main-head-video",
        selected_clip_ids=("main-head-video",),
        target_track_id="track-v3",
        at=_seconds(0),
    )
    assert not isinstance(plan, MagneticPlanRejection)

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move locked source")
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == 0
    after = coordinator.observe().project
    assert _starts(after, "track-v1")["main-head-video"] == _seconds(0)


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
        primary_clip_id="clip-b",
        selected_clip_ids=("clip-b", "clip-c"),
        target_track_id="track-v1",
        at=_seconds(0),
    )
    entries = _moves(plan)
    # The run keeps its internal order and offsets before the freed slot.
    assert entries["clip-b"].at == _seconds(0)
    assert entries["clip-c"].at == _seconds(4)
    assert entries["clip-a"].at == _seconds(6)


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
    assert entries["clip-a"].at == _seconds(10)
    assert entries["clip-a"].target_track_id == "track-v2"
    assert entries["clip-b"].at == _seconds(13)
    assert entries["clip-b"].target_track_id == "track-v2"
    assert entries["clip-c"].at == _seconds(0)


def test_move_in_keeps_non_sync_locked_source_clip_exactly() -> None:
    """``TE-REQ-104``: a plain (non-sync-locked) source Track leaves a gap.

    Moving the earlier of two Clips on a secondary Video Track into the main
    Track must not relocate the Clip that stays behind when that Track does not
    participate in the sync rule, and the source Track must survive because it
    still holds content.
    """

    project = _project(v2_sync_locked=False)
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(editor, editor.project,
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
    assert entries["source-b"].at == _seconds(3)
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


def test_move_in_preserves_sync_locked_source_track() -> None:
    """Move-in makes room only on main and its linked companions."""

    project = _project(v2_sync_locked=True)
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(editor, editor.project,
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=_seconds(12),
        source_range=TimeRange(_seconds(0), _seconds(2)),
        clip_id="source-tail",
    )
    insert_media_clip(editor, editor.project,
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
    assert entries["source-b"].at == _seconds(3)
    assert "overlay-downstream" not in entries
    assert entries["clip-b"].at == _seconds(7)
    assert entries["clip-c"].at == _seconds(11)

    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Magnetic move in")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert _starts(after, "track-v2")["overlay-downstream"] == _seconds(7)
    assert _starts(after, "track-v2")["source-tail"] == _seconds(12)
    assert "track-v2" in {track.id for track in after.timeline.tracks}


def test_move_in_displaces_main_downstream_only() -> None:
    project = _project(v2_sync_locked=True)
    plan = _plan_move(
        project,
        primary_clip_id="overlay-downstream",
        selected_clip_ids=("overlay-downstream",),
        target_track_id="track-v1",
        at=_seconds(3),
    )
    entries = _moves(plan)
    assert entries["clip-c"].at == _seconds(9)
    assert "audio-downstream" not in entries
    assert "subtitle-downstream" not in entries
    _, session = _stage(project)
    from movix.app import TimelineEditCoordinator
    from movix.editing import ProjectEditStatus

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.execute(*plan, name="Move into main")
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project.timeline
    # Independent tracks keep absolute time; only the main lane shifts.
    assert after.get_clip("audio-downstream").timeline_range.start == (
        _seconds(7)
    )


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
    assert entries["clip-b"].at == _seconds(3)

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
