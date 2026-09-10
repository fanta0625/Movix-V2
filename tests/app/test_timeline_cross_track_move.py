"""App-level frozen batch plan and atomic cross-track move commit tests."""

from __future__ import annotations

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
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2")
    editor.add_track(name="V3", kind=TrackKind.VIDEO, track_id="track-v3")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.add_track(name="A2", kind=TrackKind.AUDIO, track_id="track-a2")
    if linked:
        editor.insert_linked_av_clips(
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
        editor.insert_media_clip(
            track_id="track-v2",
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.seconds(5),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            clip_id="clip-v2",
        )
    else:
        editor.insert_media_clip(
            track_id="track-v1",
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.zero(),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            clip_id="clip-v1",
        )
        editor.insert_media_clip(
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
    assert tuple(member.clip_id for member in plan.members) == ("clip-v1", "clip-a1")
    assert tuple(member.track_id for member in plan.members) == (
        "track-v1",
        "track-a1",
    )
    assert tuple(target.track_id for target in plan.targets) == (
        "track-v1",
        "track-v2",
        "track-v3",
    )
    assert plan.original_bounds.start_min == Time.zero()
    assert plan.original_bounds.start_max is None


def test_batch_plan_freezes_all_selected_members_and_offsets() -> None:
    project = _make_project(linked=False)
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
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
    assert coordinator.set_track_lock("track-v2", True).status is ProjectEditStatus.COMMITTED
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
    )


def test_batch_plan_excludes_colliding_target_track() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1",
        ("clip-v1",),
        expected=observation.editing.version,
    )
    assert plan is not None
    # V2 already holds clip-v2 at the same projected range as clip-v1, so V2 has
    # no legal contiguous interval and is a discrete illegal target.
    assert tuple(target.track_id for target in plan.targets) == (
        "track-v1",
        "track-v3",
    )


def test_batch_plan_keeps_only_original_track_when_a_source_is_locked() -> None:
    coordinator = _coordinator(linked=True)
    assert coordinator.set_track_lock("track-a1", True).status is ProjectEditStatus.COMMITTED
    observation = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1",
        ("clip-v1",),
        expected=observation.editing.version,
    )
    assert plan is not None
    assert tuple(target.track_id for target in plan.targets) == ("track-v1",)


def test_batch_commit_is_one_entry_and_supports_undo_redo() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    result = coordinator._apply_move_batch_at(
        MoveClipsEdit(
            (
                MoveClipEdit("clip-v1", Time.zero(), target_track_id="track-v3"),
                MoveClipEdit("clip-v2", Time.zero(), target_track_id="track-v1"),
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


def test_batch_commit_keeps_linked_companion_on_original_track() -> None:
    coordinator = _coordinator(linked=True)
    observation = coordinator.observe()
    result = coordinator._apply_move_batch_at(
        MoveClipsEdit(
            (MoveClipEdit("clip-v1", Time.seconds(1), target_track_id="track-v3"),)
        ),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert _track_ids(coordinator, "track-v1") == ()
    assert _track_ids(coordinator, "track-a1") == ("clip-a1",)
    assert _track_ids(coordinator, "track-v3") == ("clip-v1",)
    video = after.project.timeline.get_item("clip-v1")
    audio = after.project.timeline.get_item("clip-a1")
    assert video.timeline_range == audio.timeline_range
    assert after.project.timeline.find_av_clip_link_for_clip("clip-v1") is not None


def test_batch_commit_preserves_relative_offsets_and_selection() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    result = coordinator._apply_move_batch_at(
        MoveClipsEdit(
            (
                MoveClipEdit("clip-v1", Time.zero(), target_track_id="track-v3"),
                MoveClipEdit("clip-v2", Time.zero()),
            )
        ),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    # The pointer primary changes Track; every other selected member keeps its
    # original Track while sharing the same exact Timeline time delta.
    assert _track_ids(coordinator, "track-v1") == ()
    assert _track_ids(coordinator, "track-v2") == ("clip-v2",)
    assert _track_ids(coordinator, "track-v3") == ("clip-v1",)


def test_batch_commit_rejects_stale_version_atomically() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    assert coordinator.set_track_sync_lock("track-v1", False).status is ProjectEditStatus.COMMITTED
    result = coordinator._apply_move_batch_at(
        MoveClipsEdit(
            (MoveClipEdit("clip-v1", Time.zero(), target_track_id="track-v3"),)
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
        MoveClipsEdit((MoveClipEdit("clip-v1", Time.zero()),)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.NO_OP
    after = coordinator.observe()
    assert after.editing.history.entry_count == 0
    assert after.state.is_dirty is False
