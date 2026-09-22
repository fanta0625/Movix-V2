"""Integration and regression tests for persistent Track Lock / Sync Lock."""

from __future__ import annotations
from tests.core.support import insert_av_clip

from fractions import Fraction
from pathlib import Path
from uuid import uuid4

from movix.app import (
    CommandId,
    CommandResultStatus,
    OpenWorkspaceProjectRequest,
    SaveWorkspaceProjectRequest,
    SetTrackLockCommandPayload,
    SetTrackSyncLockCommandPayload,
    TimelineEditCoordinator,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    WorkspaceLifecycleResultStatus,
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
from movix.editing import (
    DeleteClipEdit,
    MoveClipEdit,
    ProjectEditingErrorCode,
    ProjectEditStatus,
    SplitClipEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
)
from tests.app.test_track_add_remove import (
    app_new_request,
    make_project_with_tracks,
    stage_session,
)


def make_linked_project() -> Project:
    project = Project.create(
        name="Track Lock Test Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Linked A/V",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/linked.mov",
        ),
        streams=(
            VideoStream(
                id="v0",
                duration=Time.seconds(10),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="a0",
                duration=Time.seconds(10),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    insert_av_clip(editor,
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="v0",
        audio_stream_id="a0",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
        video_name="Linked video",
        audio_name="Linked audio",
    )
    return project


def _assert_rejected_atomically(
    coordinator: TimelineEditCoordinator,
    result,
    *,
    before,
) -> None:
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    assert result.error.cause_code == "track_locked"
    after = coordinator.observe()
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing.history.entry_count == before.editing.history.entry_count
    assert after.editing.history.cursor == before.editing.history.cursor
    assert after.state.is_dirty == before.state.is_dirty
    assert after.state.project_revision == before.state.project_revision


def _lock(coordinator: TimelineEditCoordinator, track_id: str) -> None:
    result = coordinator.set_track_locked(track_id, True)
    assert result.status is ProjectEditStatus.COMMITTED


def test_coordinator_lock_and_sync_lock_are_single_transactions() -> None:
    _, session = stage_session(project=make_project_with_tracks())
    coordinator = TimelineEditCoordinator(project_session=session)
    initial = coordinator.observe()
    assert initial.project.timeline.get_track("track-v1").locked is False
    assert initial.project.timeline.get_track("track-v1").sync_locked is True
    initial_revision = initial.state.project_revision

    lock_result = coordinator.set_track_locked("track-v1", True)
    assert lock_result.status is ProjectEditStatus.COMMITTED
    after_lock = coordinator.observe()
    assert after_lock.project.timeline.get_track("track-v1").locked is True
    assert after_lock.state.is_dirty is True
    assert after_lock.state.project_revision == initial_revision + 1
    assert after_lock.editing.history.entry_count == 1
    assert after_lock.editing.history.cursor == 1

    # An identical explicit value is a no-op, not a second history entry.
    noop = coordinator.set_track_locked("track-v1", True)
    assert noop.status is ProjectEditStatus.NO_OP
    assert coordinator.observe().editing.history.entry_count == 1

    sync_result = coordinator.set_track_sync_locked("track-a1", False)
    assert sync_result.status is ProjectEditStatus.COMMITTED
    after_sync = coordinator.observe()
    assert after_sync.project.timeline.get_track("track-a1").sync_locked is False
    assert after_sync.project.timeline.get_track("track-v1").locked is True
    assert after_sync.editing.history.entry_count == 2

    # Undo/Redo restore the exact persisted lock state.
    session.editing.undo(expected=after_sync.editing.version)
    assert coordinator.observe().project.timeline.get_track(
        "track-a1"
    ).sync_locked is True
    session.editing.undo(
        expected=coordinator.observe().editing.version
    )
    assert coordinator.observe().project.timeline.get_track("track-v1").locked is False
    assert coordinator.observe().state.is_dirty is False

    session.editing.redo(expected=coordinator.observe().editing.version)
    assert coordinator.observe().project.timeline.get_track("track-v1").locked is True
    session.editing.redo(expected=coordinator.observe().editing.version)
    assert coordinator.observe().project.timeline.get_track(
        "track-a1"
    ).sync_locked is False


def test_locked_track_blocks_clip_edits_atomically() -> None:
    _, session = stage_session(project=make_linked_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    _lock(coordinator, "track-v1")
    before = coordinator.observe()

    operations = (
        MoveClipEdit("clip-v1", "track-v1", Time.seconds(3)),
        TrimClipStartEdit("clip-v1", Time.seconds(0)),
        TrimClipEndEdit("clip-v1", Time.seconds(1)),
        SplitClipEdit("clip-v1", Time.seconds(1), "clip-v1-right", ("clip-v1-element-v-r", "clip-v1-element-a-r")),
        DeleteClipEdit("clip-v1"),
    )
    for operation in operations:
        result = coordinator.execute(
            operation,
            name="Locked edit",
            impact_summary=("clip-v1",),
        )
        _assert_rejected_atomically(coordinator, result, before=before)


def test_locked_unrelated_track_does_not_block_a_media_clip_edit() -> None:
    _, session = stage_session(project=make_linked_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    # ``track-a1`` is an empty, unrelated Media Track. Locking it must not
    # contaminate an edit of the composite Clip that lives on ``track-v1``.
    _lock(coordinator, "track-a1")

    result = coordinator.execute(
        MoveClipEdit("clip-v1", "track-v1", Time.seconds(3)),
        name="Move composite clip",
        impact_summary=("clip-v1",),
    )
    assert result.status is ProjectEditStatus.COMMITTED
    moved = coordinator.observe().project.timeline
    assert moved.get_clip("clip-v1").timeline_range.start == Time.seconds(3)
    assert moved.get_track("track-a1").locked is True


def test_locked_track_rejects_remove_but_allows_rename_and_reorder() -> None:
    _, session = stage_session(project=make_project_with_tracks())
    coordinator = TimelineEditCoordinator(project_session=session)
    _lock(coordinator, "track-v1")
    _lock(coordinator, "track-a1")
    before = coordinator.observe()

    remove = coordinator.remove_track("track-v1")
    _assert_rejected_atomically(coordinator, remove, before=before)

    rename = coordinator.rename_track("track-v1", "Primary")
    assert rename.status is ProjectEditStatus.COMMITTED
    assert coordinator.observe().project.timeline.get_track("track-v1").name == (
        "Primary"
    )
    assert coordinator.observe().project.timeline.get_track("track-v1").locked is True

    reorder = coordinator.reorder_track("track-v1", 0)
    assert reorder.status in (
        ProjectEditStatus.COMMITTED,
        ProjectEditStatus.NO_OP,
    )


def test_sync_lock_persists_without_insert_or_ripple_behaviour() -> None:
    _, session = stage_session(project=make_linked_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()

    result = coordinator.set_track_sync_locked("track-v1", False)
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.project.timeline.get_track("track-v1").sync_locked is False
    assert after.state.is_dirty is True
    # No ripple/insert mutation was fabricated: content and time are unchanged.
    assert after.project.timeline.get_clip("clip-v1").timeline_range == (
        before.project.timeline.get_clip("clip-v1").timeline_range
    )


def test_lock_toggle_rejects_invalid_track_and_stale_revision() -> None:
    _, session = stage_session(project=make_project_with_tracks())
    coordinator = TimelineEditCoordinator(project_session=session)
    initial_version = coordinator.observe().editing.version

    missing = coordinator.set_track_locked("missing-track", True)
    assert missing.status is ProjectEditStatus.REJECTED
    assert missing.error is not None
    assert missing.error.cause_code == "entity_not_found"

    assert coordinator.set_track_locked("track-v1", True).status is (
        ProjectEditStatus.COMMITTED
    )
    stale = coordinator.set_track_sync_locked(
        "track-a1",
        False,
        expected=initial_version,
    )
    assert stale.status is ProjectEditStatus.REJECTED
    assert stale.error is not None
    assert stale.error.code is ProjectEditingErrorCode.PROJECT_STALE


def test_router_dispatches_lock_and_sync_lock_commands(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project_path = tmp_path / "lock_router.movix"
    workspace.new_project(
        app_new_request("LockRouter", project_path, router.snapshot().workspace_revision)
    )
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    coordinator = TimelineEditCoordinator(project_session=session)
    coordinator.add_track(TrackKind.MEDIA, name="V1", track_id="track-v1")
    coordinator.add_track(TrackKind.MEDIA, name="A1", track_id="track-a1")
    fresh_target = router.snapshot().current_target
    assert fresh_target is not None
    target = fresh_target
    track_id = session.observe().project.timeline.tracks[0].id

    lock = router.dispatch(
        WorkspaceCommandInvocation(
            f"inv-{uuid4().hex}",
            CommandId.EDIT_SET_TRACK_LOCK,
            router.snapshot().workspace_revision,
            target=target,
            payload=SetTrackLockCommandPayload(track_id, True),
        )
    )
    assert lock.status is CommandResultStatus.EXECUTED
    assert session.observe().project.timeline.get_track(track_id).locked is True

    fresh = router.snapshot().current_target
    assert fresh is not None
    sync = router.dispatch(
        WorkspaceCommandInvocation(
            f"inv-{uuid4().hex}",
            CommandId.EDIT_SET_TRACK_SYNC_LOCK,
            router.snapshot().workspace_revision,
            target=fresh,
            payload=SetTrackSyncLockCommandPayload(track_id, False),
        )
    )
    assert sync.status is CommandResultStatus.EXECUTED
    assert session.observe().project.timeline.get_track(
        track_id
    ).sync_locked is False
    assert session.observe().editing.history.entry_count == 4


def test_lock_and_sync_lock_survive_save_and_reopen(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project_path = tmp_path / "lock_round_trip.movix"
    workspace.new_project(
        app_new_request("LockRoundTrip", project_path, router.snapshot().workspace_revision)
    )
    tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    coordinator = TimelineEditCoordinator(project_session=session)
    coordinator.add_track(TrackKind.MEDIA, name="V1", track_id="track-v1")
    coordinator.add_track(TrackKind.MEDIA, name="A1", track_id="track-a1")
    assert coordinator.set_track_locked("track-v1", True).status is (
        ProjectEditStatus.COMMITTED
    )
    assert coordinator.set_track_sync_locked("track-a1", False).status is (
        ProjectEditStatus.COMMITTED
    )

    target = router.snapshot().current_target
    assert target is not None
    save = router.dispatch(
        WorkspaceCommandInvocation(
            f"inv-{uuid4().hex}",
            CommandId.DOCUMENT_SAVE,
            router.snapshot().workspace_revision,
            target=target,
            payload=SaveWorkspaceProjectRequest(
                target.tab_id,
                target.session_id,
                target.expected_tab_revision,
                target.expected_session_revision,
                target.expected_project_revision,
            ),
        )
    )
    assert save.status is CommandResultStatus.EXECUTED
    assert session.observe().state.is_dirty is False

    fresh_workspace = Workspace()
    opened = fresh_workspace.open_project(
        OpenWorkspaceProjectRequest(
            project_path,
            fresh_workspace.observe().workspace_revision,
        )
    )
    assert opened.status is WorkspaceLifecycleResultStatus.COMMITTED
    reopened_tab = fresh_workspace.observe().tabs[0]
    reopened = fresh_workspace.get_project_session(
        tab_id=reopened_tab.tab_id,
        session_id=reopened_tab.session_id,
    )
    tracks = reopened.observe().project.timeline.tracks
    assert tracks[0].locked is True
    assert tracks[0].sync_locked is True
    assert tracks[1].locked is False
    assert tracks[1].sync_locked is False
    assert reopened.observe().state.is_dirty is False
