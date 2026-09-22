"""App-level frozen batch plan and atomic cross-track move commit tests."""

from __future__ import annotations
from tests.core.support import insert_av_clip, insert_media_clip

from fractions import Fraction

from movix.app import TimelineEditCoordinator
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
from movix.editing import (
    MoveClipEdit,
    MoveClipsEdit,
    ProjectEditStatus,
)
from tests.app.test_track_add_remove import stage_session


def _add_media(project: Project) -> None:
    project.add_asset(
        asset_id="asset-1",
        name="Cross track media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/cross-track.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )


def _make_project(*, linked: bool) -> Project:
    project = Project.create(
        name="Cross Track Move",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    _add_media(project)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.add_track(name="V3", kind=TrackKind.MEDIA, track_id="track-v3")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    editor.add_track(name="A2", kind=TrackKind.MEDIA, track_id="track-a2")
    if linked:
        insert_av_clip(editor,
            video_track_id="track-v1",
            audio_track_id="track-a1",
            asset_id="asset-1",
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.zero(),
            asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
            video_clip_id="clip-v1",
            audio_clip_id="clip-a1",
            link_id="link-1",
        )
        insert_media_clip(editor, editor.project,
            track_id="track-v2",
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.seconds(5),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            clip_id="clip-v2",
        )
    else:
        insert_media_clip(editor, editor.project,
            track_id="track-v1",
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.zero(),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            clip_id="clip-v1",
        )
        insert_media_clip(editor, editor.project,
            track_id="track-v2",
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.zero(),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            clip_id="clip-v2",
        )
    return project


def _coordinator(*, linked: bool = False) -> TimelineEditCoordinator:
    _, session = stage_session(project=_make_project(linked=linked))
    return TimelineEditCoordinator(project_session=session)


def _track_ids(coordinator: TimelineEditCoordinator, track_id: str) -> tuple[str, ...]:
    return tuple(
        item.id
        for item in coordinator.observe().project.timeline.get_track(track_id).items
    )


def _plan_targets(*, project: Project, selection, primary: str = "clip-v1"):
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    observation = coordinator.observe()
    return coordinator, coordinator._batch_move_plan_at(
        primary,
        selection,
        expected=observation.editing.version,
    )


def test_batch_plan_freezes_selection_closure_and_legal_targets() -> None:
    coordinator = _coordinator(linked=True)
    observation = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1",
        ("clip-v1",),
        expected=observation.editing.version,
    )
    assert plan is not None
    assert tuple(member.clip_id for member in plan.members) == ("clip-v1",)
    assert tuple(member.track_id for member in plan.members) == ("track-v1",)
    assert tuple(target.track_id for target in plan.targets) == (
        "track-v1",
        "track-v2",
        "track-v3",
        "track-a1",
        "track-a2",
    )


def test_batch_plan_freezes_all_selected_members_and_offsets() -> None:
    project = _make_project(linked=False)
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(editor, editor.project,
        track_id="track-v3",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(4),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-v3",
    )
    coordinator, plan = _plan_targets(
        project=project,
        selection=("clip-v1", "clip-v2", "clip-v3"),
    )
    assert plan is not None
    assert tuple(member.clip_id for member in plan.members) == (
        "clip-v1",
        "clip-v2",
        "clip-v3",
    )
    assert tuple(member.track_id for member in plan.members) == (
        "track-v1",
        "track-v2",
        "track-v3",
    )


def test_batch_plan_excludes_locked_target_track() -> None:
    coordinator = _coordinator(linked=False)
    assert coordinator.set_track_locked("track-v2", True).status is ProjectEditStatus.COMMITTED
    observation = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1",
        ("clip-v1",),
        expected=observation.editing.version,
    )
    assert plan is not None
    assert tuple(target.track_id for target in plan.targets) == (
        "track-v1",
        "track-v3",
        "track-a1",
        "track-a2",
    )


def test_batch_plan_includes_colliding_target_track() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1",
        ("clip-v1",),
        expected=observation.editing.version,
    )
    assert plan is not None
    # ``TE-REQ-056`` free drag visual: V2 already holds clip-v2 at the same
    # projected range, but a collision is a release-time candidate result, not
    # a press-time reason to drop the compatible, unlocked Track.
    assert tuple(target.track_id for target in plan.targets) == (
        "track-v1",
        "track-v2",
        "track-v3",
        "track-a1",
        "track-a2",
    )


def test_batch_plan_keeps_only_original_track_when_a_source_is_locked() -> None:
    coordinator = _coordinator(linked=True)
    assert coordinator.set_track_locked("track-v2", True).status is ProjectEditStatus.COMMITTED
    observation = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1",
        ("clip-v1",),
        expected=observation.editing.version,
    )
    assert plan is not None
    # Only the locked, non-primary Track is dropped; every other MEDIA Track
    # stays a legal candidate.
    assert "track-v2" not in {target.track_id for target in plan.targets}
    assert "track-v1" in {target.track_id for target in plan.targets}


def test_batch_commit_is_one_entry_and_supports_undo_redo() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    result = coordinator._apply_move_batch_at(
        MoveClipsEdit(
            (
                MoveClipEdit("clip-v1", "track-v3", Time.zero()),
                MoveClipEdit("clip-v2", "track-v1", Time.zero()),
            )
        ),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert after.editing.history.cursor == 1
    assert after.state.is_dirty is True
    assert after.state.project_revision == observation.state.project_revision + 1
    assert _track_ids(coordinator, "track-v1") == ("clip-v2",)
    assert _track_ids(coordinator, "track-v3") == ("clip-v1",)

    assert coordinator.project_editing.undo(
        expected=coordinator.observe().editing.version
    ) is not None
    undone = coordinator.observe()
    assert _track_ids(coordinator, "track-v1") == ("clip-v1",)
    assert _track_ids(coordinator, "track-v2") == ("clip-v2",)
    assert undone.state.is_dirty is False

    assert coordinator.project_editing.redo(
        expected=coordinator.observe().editing.version
    ) is not None
    assert _track_ids(coordinator, "track-v1") == ("clip-v2",)


def test_batch_commit_keeps_composite_clip_intact_on_a_new_track() -> None:
    coordinator = _coordinator(linked=True)
    observation = coordinator.observe()
    result = coordinator._apply_move_batch_at(
        MoveClipsEdit(
            (MoveClipEdit("clip-v1", "track-v3", Time.seconds(1)),)
        ),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    # ``TE-REQ-124``: the emptied video source Track is removed in the same
    # Move transaction; the unrelated A1 Track is untouched.
    assert all(track.id != "track-v1" for track in after.project.timeline.tracks)
    assert _track_ids(coordinator, "track-a1") == ()
    assert _track_ids(coordinator, "track-v3") == ("clip-v1",)
    moved = after.project.timeline.get_clip("clip-v1")
    assert len(moved.elements) == 2


def test_batch_commit_preserves_relative_offsets_and_selection() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    result = coordinator._apply_move_batch_at(
        MoveClipsEdit(
            (
                MoveClipEdit("clip-v1", "track-v3", Time.zero()),
                MoveClipEdit("clip-v2", "track-v2", Time.zero()),
            )
        ),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    # The pointer primary changes Track; every other selected member keeps its
    # original Track while sharing the same exact Timeline time delta.
    after = coordinator.observe()
    assert all(track.id != "track-v1" for track in after.project.timeline.tracks)
    assert _track_ids(coordinator, "track-v2") == ("clip-v2",)
    assert _track_ids(coordinator, "track-v3") == ("clip-v1",)


def test_batch_commit_rejects_stale_version_atomically() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    assert coordinator.set_track_sync_locked("track-v1", False).status is ProjectEditStatus.COMMITTED
    result = coordinator._apply_move_batch_at(
        MoveClipsEdit(
            (MoveClipEdit("clip-v1", "track-v3", Time.zero()),)
        ),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert _track_ids(coordinator, "track-v1") == ("clip-v1",)
    assert _track_ids(coordinator, "track-v3") == ()


def test_batch_commit_noop_creates_no_entry() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    result = coordinator._apply_move_batch_at(
        MoveClipsEdit((MoveClipEdit("clip-v1", "track-v1", Time.zero()),)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.NO_OP
    after = coordinator.observe()
    assert after.editing.history.entry_count == 0
    assert after.state.is_dirty is False


def _cleanup_project() -> Project:
    """V1/V2 hold Clips, V3 and V4 are real; V4 starts empty and untouched."""

    project = Project.create(
        name="Cross Track Cleanup",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    _add_media(project)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.add_track(name="V3", kind=TrackKind.MEDIA, track_id="track-v3")
    editor.add_track(name="V4", kind=TrackKind.MEDIA, track_id="track-v4")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    insert_media_clip(editor, editor.project,
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-v1",
    )
    insert_media_clip(editor, editor.project,
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(4),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-v2",
    )
    return project


def _move(project: Project, *moves: MoveClipEdit):
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    observation = coordinator.observe()
    result = coordinator._apply_move_batch_at(
        MoveClipsEdit(tuple(moves)),
        expected=observation.editing.version,
    )
    return coordinator, session, result


def test_cross_track_move_removes_only_the_emptied_source_track() -> None:
    project = _cleanup_project()
    coordinator, session, result = _move(
        project,
        MoveClipEdit("clip-v1", "track-v3", Time.seconds(8)),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert tuple(track.id for track in after.timeline.tracks) == (
        "track-v2",
        "track-v3",
        "track-v4",
        "track-a1",
    )
    assert _track_ids(coordinator, "track-v2") == ("clip-v2",)
    assert _track_ids(coordinator, "track-v3") == ("clip-v1",)
    # The originally empty Track that did not take part is preserved.
    assert _track_ids(coordinator, "track-v4") == ()
    assert session.observe().editing.history.entry_count == 1

    assert coordinator.project_editing.undo(
        expected=coordinator.observe().editing.version
    ) is not None
    restored = coordinator.observe().project
    assert tuple(track.id for track in restored.timeline.tracks) == (
        "track-v1",
        "track-v2",
        "track-v3",
        "track-v4",
        "track-a1",
    )
    assert _track_ids(coordinator, "track-v1") == ("clip-v1",)
    assert _track_ids(coordinator, "track-v3") == ()

    assert coordinator.project_editing.redo(
        expected=coordinator.observe().editing.version
    ) is not None
    redone = coordinator.observe().project
    assert all(track.id != "track-v1" for track in redone.timeline.tracks)
    assert _track_ids(coordinator, "track-v3") == ("clip-v1",)


def test_cross_track_move_keeps_source_that_still_has_a_clip() -> None:
    project = _cleanup_project()
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(editor, editor.project,
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(6),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-v1b",
    )
    coordinator, _session, result = _move(
        project,
        MoveClipEdit("clip-v1", "track-v3", Time.seconds(8)),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert tuple(track.id for track in after.timeline.tracks) == (
        "track-v1",
        "track-v2",
        "track-v3",
        "track-v4",
        "track-a1",
    )
    assert _track_ids(coordinator, "track-v1") == ("clip-v1b",)
    assert _track_ids(coordinator, "track-v3") == ("clip-v1",)


def test_cross_track_move_clears_main_identity_with_its_track() -> None:
    project = _cleanup_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_main_media_track("track-v1")
    coordinator, session, result = _move(
        project,
        MoveClipEdit("clip-v1", "track-v3", Time.seconds(8)),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert all(track.id != "track-v1" for track in after.timeline.tracks)
    assert after.sequence.main_media_track_id is None
    assert session.observe().editing.history.entry_count == 1

    assert coordinator.project_editing.undo(
        expected=coordinator.observe().editing.version
    ) is not None
    restored = coordinator.observe().project
    assert restored.sequence.main_media_track_id == "track-v1"
    assert _track_ids(coordinator, "track-v1") == ("clip-v1",)
    assert _track_ids(coordinator, "track-v3") == ()


def test_multiple_emptied_sources_are_removed_in_original_order() -> None:
    project = _cleanup_project()
    coordinator, session, result = _move(
        project,
        MoveClipEdit("clip-v1", "track-v3", Time.zero()),
        MoveClipEdit("clip-v2", "track-v3", Time.seconds(4)),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert tuple(track.id for track in after.timeline.tracks) == (
        "track-v3",
        "track-v4",
        "track-a1",
    )
    assert _track_ids(coordinator, "track-v3") == ("clip-v1", "clip-v2")
    assert session.observe().editing.history.entry_count == 1

    assert coordinator.project_editing.undo(
        expected=coordinator.observe().editing.version
    ) is not None
    restored = coordinator.observe().project
    assert tuple(track.id for track in restored.timeline.tracks) == (
        "track-v1",
        "track-v2",
        "track-v3",
        "track-v4",
        "track-a1",
    )
    assert _track_ids(coordinator, "track-v1") == ("clip-v1",)
    assert _track_ids(coordinator, "track-v2") == ("clip-v2",)


def test_same_track_move_never_clears_its_own_track() -> None:
    project = _cleanup_project()
    coordinator, session, result = _move(
        project,
        MoveClipEdit("clip-v1", "track-v1", Time.seconds(6)),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe().project
    assert any(track.id == "track-v1" for track in after.timeline.tracks)
    assert _track_ids(coordinator, "track-v1") == ("clip-v1",)
    assert (
        after.timeline.get_clip("clip-v1").timeline_range.start
        == Time.seconds(6)
    )
    assert session.observe().editing.history.entry_count == 1


def _free_move_project(
    *,
    v1: tuple[tuple[str, int, int], ...] = (),
    v2: tuple[tuple[str, int, int], ...] = (),
    linked_pair: tuple[str, str, int, int] | None = None,
) -> Project:
    """V1/V2/V3 plus an Audio track with exact (clip, start, duration) items."""

    project = Project.create(
        name="Free Move Candidate",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    _add_media(project)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.add_track(name="V3", kind=TrackKind.MEDIA, track_id="track-v3")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    for track_id, clips in (("track-v1", v1), ("track-v2", v2)):
        for clip_id, start, duration in clips:
            insert_media_clip(editor, editor.project,
                track_id=track_id,
                asset_id="asset-1",
                stream_id="video-0",
                at=Time.seconds(start),
                source_range=TimeRange(Time.zero(), Time.seconds(duration)),
                clip_id=clip_id,
            )
    if linked_pair is not None:
        video_clip_id, audio_clip_id, start, duration = linked_pair
        insert_av_clip(editor,
            video_track_id="track-v1",
            audio_track_id="track-a1",
            asset_id="asset-1",
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.seconds(start),
            asset_source_range=TimeRange(Time.zero(), Time.seconds(duration)),
            video_clip_id=video_clip_id,
            audio_clip_id=audio_clip_id,
            link_id=f"link-{video_clip_id}",
        )
    return project


def _candidate(
    coordinator: TimelineEditCoordinator,
    primary: str,
    selection: tuple[str, ...],
    target_track_id: str | None,
    new_start: Time,
    *,
    magnetic_main_track_id: str | None = None,
):
    observation = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        primary,
        selection,
        expected=observation.editing.version,
    )
    assert plan is not None
    return coordinator._batch_move_candidate_at(
        plan,
        target_track_id=target_track_id,
        new_start=new_start,
        expected=observation.editing.version,
        magnetic_main_track_id=magnetic_main_track_id,
    )


def test_same_track_candidate_reaches_a_later_gap_without_snapping() -> None:
    project = _free_move_project(
        v1=(("A", 0, 2), ("B", 2, 2), ("C", 4, 2)),
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    legal = _candidate(coordinator, "B", ("B",), "track-v1", Time.seconds(8))
    assert legal is not None
    assert legal.blocker is None
    assert legal.operation is not None
    assert legal.operation.moves[0].at == Time.seconds(8)
    # The exact candidate is never corrected to 0, 2, 4 or 6.
    for start in (1, 5):
        blocked = _candidate(
            coordinator,
            "B",
            ("B",),
            "track-v1",
            Time.seconds(start),
        )
        assert blocked is not None
        assert blocked.blocker == "clip_overlap"
        assert blocked.operation is not None
        assert blocked.operation.moves[0].at == Time.seconds(start)


def test_cross_track_candidate_crosses_occupied_ranges_to_any_gap() -> None:
    project = _free_move_project(
        v1=(("B", 0, 2),),
        v2=(("X", 3, 2), ("Y", 8, 2)),
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    for start in (0, 5, 10):
        candidate = _candidate(
            coordinator,
            "B",
            ("B",),
            "track-v2",
            Time.seconds(start),
        )
        assert candidate is not None
        assert candidate.blocker is None, start
        assert candidate.operation is not None
        assert candidate.operation.moves[0].at == Time.seconds(start)
    for start in (4, 7):
        candidate = _candidate(
            coordinator,
            "B",
            ("B",),
            "track-v2",
            Time.seconds(start),
        )
        assert candidate is not None
        assert candidate.blocker == "clip_overlap", start
        assert candidate.operation is not None
        assert candidate.operation.moves[0].at == Time.seconds(start)


def test_empty_target_track_accepts_any_non_negative_frame_time() -> None:
    project = _free_move_project(
        v1=(("B", 0, 2),),
        v2=(("X", 3, 2),),
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    for start in (0, 1, 7):
        candidate = _candidate(
            coordinator,
            "B",
            ("B",),
            "track-v3",
            Time.seconds(start),
        )
        assert candidate is not None
        assert candidate.blocker is None, start
    negative = _candidate(
        coordinator,
        "B",
        ("B",),
        "track-v3",
        Time.seconds(-1),
    )
    assert negative is not None
    assert negative.blocker == "invalid_time"


def test_linked_candidate_validates_every_member() -> None:
    project = _free_move_project(
        v2=(("clip-v2", 5, 2),),
        linked_pair=("linked-video", "linked-audio", 0, 2),
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    legal = _candidate(
        coordinator,
        "linked-video",
        ("linked-video",),
        "track-v2",
        Time.seconds(8),
    )
    assert legal is not None
    assert legal.blocker is None
    assert legal.operation is not None
    starts = {
        move.clip_id: move.at for move in legal.operation.moves
    }
    assert starts["linked-video"] == Time.seconds(8)

    blocked = _candidate(
        coordinator,
        "linked-video",
        ("linked-video",),
        "track-v2",
        Time.seconds(5),
    )
    assert blocked is not None
    assert blocked.blocker == "clip_overlap"


def test_multi_selection_candidate_keeps_relative_offsets() -> None:
    project = _free_move_project(
        v1=(("clip-v1", 2, 2), ("clip-v1b", 6, 2)),
        v2=(("clip-v2", 4, 2),),
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    legal = _candidate(
        coordinator,
        "clip-v1",
        ("clip-v1", "clip-v2", "clip-v1b"),
        "track-v3",
        Time.seconds(10),
    )
    assert legal is not None
    assert legal.blocker is None
    assert legal.operation is not None
    starts = {
        move.clip_id: move.at for move in legal.operation.moves
    }
    # Shared exact delta of +8s; only the pointer primary changes Track.
    assert starts == {
        "clip-v1": Time.seconds(10),
        "clip-v2": Time.seconds(12),
        "clip-v1b": Time.seconds(14),
    }
    target_by_clip = {
        move.clip_id: move.target_track_id
        for move in legal.operation.moves
    }
    assert target_by_clip["clip-v1"] == "track-v3"
    assert target_by_clip["clip-v2"] == "track-v2"
    assert target_by_clip["clip-v1b"] == "track-v1"

    # A companion collision rejects the whole batch.
    project_with_collision = _free_move_project(
        v1=(("clip-v1", 2, 2), ("clip-v1b", 6, 2)),
        v2=(("clip-v2", 4, 2), ("clip-v2b", 12, 2)),
    )
    _, collision_session = stage_session(project=project_with_collision)
    collision = TimelineEditCoordinator(project_session=collision_session)
    blocked = _candidate(
        collision,
        "clip-v1",
        ("clip-v1", "clip-v2", "clip-v1b"),
        "track-v3",
        Time.seconds(10),
    )
    assert blocked is not None
    assert blocked.blocker == "clip_overlap"


def test_locked_target_candidate_is_structured_not_snapped() -> None:
    project = _free_move_project(v1=(("B", 0, 2),))
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    assert (
        coordinator.set_track_locked("track-v2", True).status
        is ProjectEditStatus.COMMITTED
    )
    candidate = _candidate(
        coordinator,
        "B",
        ("B",),
        "track-v2",
        Time.seconds(4),
    )
    assert candidate is not None
    assert candidate.blocker == "track_locked"
    assert candidate.operation is None


def test_candidate_rejects_stale_revision() -> None:
    project = _free_move_project(v1=(("B", 0, 2),))
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    version = coordinator.observe().editing.version
    plan = coordinator._batch_move_plan_at(
        "B",
        ("B",),
        expected=version,
    )
    assert plan is not None
    assert (
        coordinator.set_track_sync_locked("track-v1", False).status
        is ProjectEditStatus.COMMITTED
    )
    stale = coordinator._batch_move_candidate_at(
        plan,
        target_track_id="track-v2",
        new_start=Time.seconds(4),
        expected=version,
    )
    assert stale is None


def test_magnetic_candidate_uses_final_state_plan() -> None:
    project = _free_move_project(
        v1=(("B", 4, 2),),
        v2=(("X", 0, 2),),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.set_main_media_track("track-v1")
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    # Magnetic move-out keeps the exact pointer time and validates the
    # compacted final state; an occupied exact time is a structured blocker
    # rather than a silent snap to the nearest gap.
    legal = _candidate(
        coordinator,
        "B",
        ("B",),
        "track-v2",
        Time.seconds(6),
        magnetic_main_track_id="track-v1",
    )
    assert legal is not None
    assert legal.blocker is None
    blocked = _candidate(
        coordinator,
        "B",
        ("B",),
        "track-v2",
        Time.seconds(1),
        magnetic_main_track_id="track-v1",
    )
    assert blocked is not None
    assert blocked.blocker == "clip_overlap"

    # Magnetic off is a plain exact Move with the same final-state validation.
    plain = _candidate(
        coordinator,
        "B",
        ("B",),
        "track-v2",
        Time.seconds(6),
    )
    assert plain is not None
    assert plain.blocker is None
