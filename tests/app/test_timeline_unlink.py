"""App-level Router tests for the atomic Timeline Unlink command.

These tests lock down ``TE-REQ-049A`` / ``TE-SC-003`` through the unique
``WorkspaceCommandRouter``: the Edit > Unlink entry is available only while the
current primary resolves to a complete linked A/V pair, commits exactly one
transaction that deletes only the link, publishes the two now-independent
Clips as the derived selection, and rejects locked, non-linked and stale
targets with zero side effects.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from uuid import uuid4

import pytest

from movix.app import (
    CommandId,
    CommandResultStatus,
    FocusScope,
    OpenWorkspaceProjectRequest,
    SaveWorkspaceProjectRequest,
    SwitchCurrentTabRequest,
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
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    target_project_to_v04_bytes,
)
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    SetTrackLockEdit,
)


def _open_project(
    router: WorkspaceCommandRouter, project: Project, path: Path
) -> None:
    context = ProjectDocumentContext(
        MediaPathFlavor.WINDOWS,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(
        target_project_to_v04_bytes(project, target_context=context)
    )
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"open-{path.stem}-{uuid4().hex}",
            CommandId.DOCUMENT_OPEN,
            before.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            path.resolve(),
            initial.origin.captured_workspace_revision,
        ),
    )


def _make_project(
    name: str, *, linked: bool = True, extra_video: bool = False
) -> Project:
    project = Project.create(
        name=name,
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Unlink Asset",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/unlink.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(30),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(30),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    source_range = TimeRange(Time.seconds(2), Time.seconds(4))
    if linked:
        editor.insert_linked_av_clips(
            video_track_id="track-v1",
            audio_track_id="track-a1",
            asset_id="asset-1",
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.seconds(1),
            asset_source_range=source_range,
            video_clip_id="clip-v1",
            audio_clip_id="clip-a1",
            link_id="link-1",
        )
    else:
        editor.insert_media_clip(
            track_id="track-v1",
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.seconds(1),
            source_range=source_range,
            clip_id="clip-v1",
        )
    if extra_video:
        editor.insert_media_clip(
            track_id="track-v1",
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.seconds(8),
            source_range=TimeRange(Time.seconds(12), Time.seconds(2)),
            clip_id="clip-v2",
        )
    return project


def _select(
    router: WorkspaceCommandRouter,
    *,
    clip_id: str = "clip-v1",
) -> WorkspaceCommandInvocation:
    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=(clip_id,),
        primary_clip_id=clip_id,
        playhead=Time.seconds(2),
    )
    ready = router.snapshot()
    return WorkspaceCommandInvocation(
        f"unlink-{uuid4().hex}",
        CommandId.EDIT_UNLINK,
        ready.workspace_revision,
        target=ready.current_target,
    )


def _session(workspace: Workspace, target):
    return workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _router_selection(router: WorkspaceCommandRouter):
    target = router.snapshot().current_target
    assert target is not None
    projection = router._projection.tab_projection(target)
    assert projection is not None
    selection = projection.interaction.selection
    assert selection is not None
    return selection.selected_clip_ids, selection.primary_clip_id


def test_unlink_state_requires_a_linked_primary(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(
        router, _make_project("Unlink State"), tmp_path / "state.movix"
    )

    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        focus_scope=FocusScope.TIMELINE,
    )
    assert (
        router.snapshot().state_for(CommandId.EDIT_UNLINK).reason_code.value
        == "no_selection"
    )

    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        selected_clip_ids=("clip-v1",),
        primary_clip_id="clip-v1",
    )
    assert router.snapshot().state_for(CommandId.EDIT_UNLINK).enabled


def test_unlink_state_disables_a_non_linked_target(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(
        router,
        _make_project("Unlink Non Linked", linked=False),
        tmp_path / "non_linked.movix",
    )

    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=("clip-v1",),
        primary_clip_id="clip-v1",
    )

    state = router.snapshot().state_for(CommandId.EDIT_UNLINK)
    assert not state.enabled
    assert state.reason_code.value == "not_linked"


def test_unlink_dispatch_commits_one_transaction_and_publishes_two_clips(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(
        router, _make_project("Unlink Commit"), tmp_path / "commit.movix"
    )

    invocation = _select(router)
    session = _session(workspace, invocation.target)
    before = session.observe()

    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    timeline = after.project.timeline
    assert timeline.av_clip_links == ()
    assert timeline.get_item("clip-v1") == before.project.timeline.get_item(
        "clip-v1"
    )
    assert timeline.get_item("clip-a1") == before.project.timeline.get_item(
        "clip-a1"
    )
    assert after.editing.history.entry_count == 1
    assert after.editing.history.cursor == 1
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.state.is_dirty is True

    refreshed_target = router.snapshot().current_target
    assert refreshed_target is not None
    projection = router._projection.tab_projection(refreshed_target)
    selection = projection.interaction.selection
    assert selection is not None
    # The composite card's Video primary stays selected while the Audio member
    # becomes independently selectable.
    assert selection.primary_clip_id == "clip-v1"
    assert selection.selected_clip_ids == ("clip-v1",)
    assert projection.playhead == Time.seconds(2)
    assert not router.snapshot().state_for(CommandId.EDIT_UNLINK).enabled


def test_unlink_rejects_locked_companion_atomically(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(
        router, _make_project("Unlink Locked"), tmp_path / "locked.movix"
    )

    invocation = _select(router)
    session = _session(workspace, invocation.target)
    locked = session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(SetTrackLockEdit("track-a1", True),),
            name="Lock companion",
        )
    )
    assert locked.status is ProjectEditStatus.COMMITTED
    before = session.observe()
    selection_before = router.snapshot_for(
        tab_id=invocation.target.tab_id,
        session_id=invocation.target.session_id,
        runtime_id=invocation.target.runtime_id,
        runtime_generation=invocation.target.runtime_generation,
    ).selection_correlation
    ready = router.snapshot()
    locked_invocation = WorkspaceCommandInvocation(
        f"unlink-locked-{uuid4().hex}",
        CommandId.EDIT_UNLINK,
        ready.workspace_revision,
        target=ready.current_target,
    )

    result = router.dispatch(locked_invocation)

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.owner_error is not None
    assert result.owner_error.code == "track_locked"
    after = session.observe()
    assert (
        after.editing.history.entry_count
        == before.editing.history.entry_count
    )
    assert after.state.project_revision == before.state.project_revision
    assert after.project.timeline.av_clip_links == (
        before.project.timeline.av_clip_links
    )
    assert router.snapshot_for(
        tab_id=invocation.target.tab_id,
        session_id=invocation.target.session_id,
        runtime_id=invocation.target.runtime_id,
        runtime_generation=invocation.target.runtime_generation,
    ).selection_correlation == selection_before


def test_unlink_stale_target_is_zero_effect(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(
        router, _make_project("Unlink Stale"), tmp_path / "stale.movix"
    )

    invocation = _select(router)
    session = _session(workspace, invocation.target)
    session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(SetTrackLockEdit("track-v1", True),),
            name="Advance session",
        )
    )
    before = session.observe()

    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    after = session.observe()
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history == before.editing.history
    assert after.project.timeline.av_clip_links == (
        before.project.timeline.av_clip_links
    )


def test_unlink_undo_redo_and_save_reopen_round_trip(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project_path = tmp_path / "round_trip.movix"
    _open_project(
        router,
        _make_project("Unlink Round Trip"),
        project_path,
    )

    invocation = _select(router)
    result = router.dispatch(invocation)
    assert result.status is CommandResultStatus.EXECUTED
    session = _session(workspace, invocation.target)

    undo = router.dispatch(
        WorkspaceCommandInvocation(
            f"undo-{uuid4().hex}",
            CommandId.EDIT_UNDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert undo.status is CommandResultStatus.EXECUTED
    restored = session.observe().project.timeline
    link = restored.get_av_clip_link("link-1")
    assert link is not None
    assert (link.video_clip_id, link.audio_clip_id) == ("clip-v1", "clip-a1")

    redo = router.dispatch(
        WorkspaceCommandInvocation(
            f"redo-{uuid4().hex}",
            CommandId.EDIT_REDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert redo.status is CommandResultStatus.EXECUTED
    assert session.observe().project.timeline.av_clip_links == ()

    target = router.snapshot().current_target
    save = router.dispatch(
        WorkspaceCommandInvocation(
            f"save-{uuid4().hex}",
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
    reopened_timeline = reopened.observe().project.timeline
    assert reopened_timeline.av_clip_links == ()
    assert reopened_timeline.get_item("clip-v1").timeline_range == (
        TimeRange(Time.seconds(1), Time.seconds(4))
    )
    assert reopened_timeline.get_item("clip-a1").timeline_range == (
        TimeRange(Time.seconds(1), Time.seconds(4))
    )
    assert reopened.observe().state.is_dirty is False


def test_unlink_undo_normalizes_a_hidden_audio_primary(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(
        router,
        _make_project("Unlink Undo Normalize"),
        tmp_path / "normalize.movix",
    )

    invocation = _select(router)
    assert router.dispatch(invocation).status is CommandResultStatus.EXECUTED

    # The user selects the now-independent Audio Clip.
    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        selected_clip_ids=("clip-a1",),
        primary_clip_id="clip-a1",
    )
    assert _router_selection(router) == (("clip-a1",), "clip-a1")

    undo = router.dispatch(
        WorkspaceCommandInvocation(
            f"undo-{uuid4().hex}",
            CommandId.EDIT_UNDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )

    assert undo.status is CommandResultStatus.EXECUTED
    # TE-REQ-026: the restored link makes the whole composite card the selection
    # with its Video member as primary; no hidden Audio primary survives.
    assert _router_selection(router) == (("clip-v1",), "clip-v1")
    selection_correlation = router.snapshot_for(
        tab_id=invocation.target.tab_id,
        session_id=invocation.target.session_id,
        runtime_id=invocation.target.runtime_id,
        runtime_generation=invocation.target.runtime_generation,
    ).selection_correlation
    assert selection_correlation is not None


def test_unlink_undo_keeps_other_valid_multi_select_members(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(
        router,
        _make_project("Unlink Undo Multi", extra_video=True),
        tmp_path / "multi.movix",
    )

    invocation = _select(router)
    assert router.dispatch(invocation).status is CommandResultStatus.EXECUTED

    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        selected_clip_ids=("clip-a1", "clip-v2"),
        primary_clip_id="clip-a1",
    )

    undo = router.dispatch(
        WorkspaceCommandInvocation(
            f"undo-{uuid4().hex}",
            CommandId.EDIT_UNDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )

    assert undo.status is CommandResultStatus.EXECUTED
    # The linked companion collapses onto its Video member while the unrelated
    # independent Clip stays selected.
    assert _router_selection(router) == (("clip-v1", "clip-v2"), "clip-v1")


def test_unlink_multi_tab_isolation(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)

    _open_project(router, _make_project("Tab A"), tmp_path / "tab_a.movix")
    tab_a_id = workspace.observe().tabs[0].tab_id
    _open_project(router, _make_project("Tab B"), tmp_path / "tab_b.movix")
    tab_b_id = workspace.observe().tabs[1].tab_id

    snapshot = router.snapshot()
    workspace.switch_current_tab(
        SwitchCurrentTabRequest(
            tab_id=tab_a_id,
            expected_workspace_revision=snapshot.workspace_revision,
        )
    )
    invocation = _select(router)
    result = router.dispatch(invocation)
    assert result.status is CommandResultStatus.EXECUTED

    tabs = workspace.observe().tabs
    session_a = workspace.get_project_session(
        tab_id=tab_a_id, session_id=tabs[0].session_id
    )
    session_b = workspace.get_project_session(
        tab_id=tab_b_id, session_id=tabs[1].session_id
    )
    assert session_a.observe().project.timeline.av_clip_links == ()
    assert len(session_b.observe().project.timeline.av_clip_links) == 1
    assert session_b.observe().editing.history.entry_count == 0
    assert session_b.observe().state.is_dirty is False
