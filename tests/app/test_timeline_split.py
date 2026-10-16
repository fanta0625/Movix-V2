"""App-level Router tests for the atomic Timeline Blade / Split command.

These tests lock down ``TE-REQ-058`` / ``TE-SC-009`` through the unique
``WorkspaceCommandRouter``: the same Split owner resolves the selected Clip or
linked composite card, rounds the Program playhead to a legal edit frame,
commits exactly one transaction, and rejects edges, gaps, EOS, locked tracks
and stale targets with zero side effects.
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
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    WorkspaceLifecycleResultStatus,
)
from movix.core import (
    AudioStream,
    ClipCompositing,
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
)
from movix.core._clip import AudioElement, Clip, VideoElement
from movix.core import Project
from movix.core._project_codec import project_to_bytes
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
)
from movix.editing._edits import (
    SetTrackLockEdit as SetTrackLockEdit,
)
from tests.core.support import insert_media_clip


def _open_project(
    router: WorkspaceCommandRouter, project: Project, path: Path
) -> None:
    context = ProjectDocumentContext(
        MediaPathFlavor.WINDOWS,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(
        project_to_bytes(project, target_context=context)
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


def _make_project(name: str, *, linked: bool = False) -> Project:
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
        name="Split Asset",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/split.mov",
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
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    if linked:
        asset_range = TimeRange(Time.seconds(2), Time.seconds(4))
        local_range = TimeRange(Time.zero(), Time.seconds(4))
        video = VideoElement(
            "clip-v1-element-v",
            "asset-1",
            "video-0",
            asset_range,
            local_range,
        )
        audio = AudioElement(
            "clip-v1-element-a",
            "asset-1",
            "audio-0",
            asset_range,
            local_range,
        )
        editor.insert_clip(
            "track-v1",
            Clip(
                "clip-v1",
                "clip-v1",
                TimeRange(Time.seconds(1), Time.seconds(4)),
                (video, audio),
                primary_element_id=video.id,
                compositing=ClipCompositing(),
            ),
        )
    else:
        insert_media_clip(
            editor,
            project,
            track_id="track-v1",
            clip_id="clip-v1",
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.seconds(1),
            source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        )
    return project


def _select_and_seek(
    router: WorkspaceCommandRouter,
    *,
    clip_id: str = "clip-v1",
    playhead: Time,
) -> WorkspaceCommandInvocation:
    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=(clip_id,),
        primary_clip_id=clip_id,
        playhead=playhead,
    )
    ready = router.snapshot()
    return WorkspaceCommandInvocation(
        f"split-{uuid4().hex}",
        CommandId.EDIT_SPLIT,
        ready.workspace_revision,
        target=ready.current_target,
    )


def _session(workspace: Workspace, target):
    return workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def test_split_state_requires_a_selection_and_an_internal_playhead(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(router, _make_project("Split State"), tmp_path / "state.movix")

    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        focus_scope=FocusScope.TIMELINE,
        playhead=Time.seconds(3),
    )
    assert (
        router.snapshot().state_for(CommandId.EDIT_SPLIT).reason_code.value
        == "no_selection"
    )

    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        selected_clip_ids=("clip-v1",),
        primary_clip_id="clip-v1",
        playhead=Time.seconds(1),
    )
    assert not router.snapshot().state_for(CommandId.EDIT_SPLIT).enabled

    snapshot = router.snapshot()
    router.update_interaction(
        target=snapshot.current_target,
        playhead=Time.seconds(3),
    )
    assert router.snapshot().state_for(CommandId.EDIT_SPLIT).enabled


def test_split_dispatch_commits_one_transaction_and_keeps_left_identity(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(router, _make_project("Split Commit"), tmp_path / "commit.movix")

    invocation = _select_and_seek(router, playhead=Time.seconds(3))
    session = _session(workspace, invocation.target)
    before = session.observe()

    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    timeline = after.project.timeline
    left = timeline.get_clip("clip-v1")
    right = next(
        item
        for item in timeline.get_track("track-v1").items
        if item.id != "clip-v1"
    )
    assert left.timeline_range == TimeRange(Time.seconds(1), Time.seconds(2))
    assert left.video_elements[0].source_range == TimeRange(
        Time.seconds(2), Time.seconds(2)
    )
    assert right.timeline_range == TimeRange(Time.seconds(3), Time.seconds(2))
    assert right.video_elements[0].source_range == TimeRange(
        Time.seconds(4), Time.seconds(2)
    )
    assert after.editing.history.entry_count == 1
    assert after.editing.history.cursor == 1
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.state.is_dirty is True
    # TE-REQ-051: the left side keeps the original identity as primary and the
    # new right-side result is jointly highlighted.
    refreshed_target = router.snapshot().current_target
    assert refreshed_target is not None
    selection = router._projection.tab_projection(
        refreshed_target
    ).interaction.selection
    assert selection is not None
    assert selection.primary_clip_id == "clip-v1"
    assert selection.selected_clip_ids == ("clip-v1", right.id)


def test_split_playhead_rounds_to_the_nearest_edit_frame(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(router, _make_project("Split Frame"), tmp_path / "frame.movix")

    # 1.03 s at 25 fps sits on a 25.75 frame boundary; the Split owner rounds to
    # the nearest legal edit frame (26) instead of committing a partial frame.
    invocation = _select_and_seek(router, playhead=Time(103, 100))
    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.EXECUTED
    session = _session(workspace, invocation.target)
    timeline = session.observe().project.timeline
    right = next(
        item
        for item in timeline.get_track("track-v1").items
        if item.id != "clip-v1"
    )
    assert right.timeline_range.start == Time(26, 25)
    assert right.video_elements[0].source_range.start == Time(51, 25)
    assert session.observe().editing.history.entry_count == 1


@pytest.mark.parametrize(
    "playhead",
    (
        Time.seconds(1),  # left edge
        Time.seconds(5),  # right edge
        Time.zero(),  # gap / Sequence start
        Time.seconds(8),  # gap / EOS after the Clip
    ),
)
def test_split_rejects_edges_gaps_and_eos_without_policy_mutation(
    tmp_path: Path,
    playhead: Time,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(
        router,
        _make_project(f"Split Reject {playhead.to_fraction()}"),
        tmp_path / f"reject-{playhead.to_fraction()}.movix".replace("/", "_"),
    )

    invocation = _select_and_seek(router, playhead=playhead)
    session = _session(workspace, invocation.target)
    before = session.observe()
    assert not router.snapshot().state_for(CommandId.EDIT_SPLIT).enabled
    selection_correlation = router.snapshot_for(
        tab_id=invocation.target.tab_id,
        session_id=invocation.target.session_id,
        runtime_id=invocation.target.runtime_id,
        runtime_generation=invocation.target.runtime_generation,
    ).selection_correlation

    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.REJECTED
    after = session.observe()
    assert after.editing.history.entry_count == 0
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty is False
    assert after.project.timeline.get_track("track-v1").items == (
        before.project.timeline.get_track("track-v1").items
    )
    assert router.snapshot_for(
        tab_id=invocation.target.tab_id,
        session_id=invocation.target.session_id,
        runtime_id=invocation.target.runtime_id,
        runtime_generation=invocation.target.runtime_generation,
    ).selection_correlation == selection_correlation


def test_split_linked_pair_once_keeps_both_sides_linked(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(
        router,
        _make_project("Split Linked", linked=True),
        tmp_path / "linked.movix",
    )

    invocation = _select_and_seek(router, playhead=Time.seconds(3))
    result = router.dispatch(invocation)

    assert result.status is CommandResultStatus.EXECUTED
    session = _session(workspace, invocation.target)
    timeline = session.observe().project.timeline
    left = timeline.get_clip("clip-v1")
    assert len(left.video_elements) == 1 and len(left.audio_elements) == 1
    right_video = next(
        item
        for item in timeline.get_track("track-v1").items
        if item.id != "clip-v1"
    )
    assert len(right_video.video_elements) == 1
    assert len(right_video.audio_elements) == 1
    assert right_video.timeline_range == TimeRange(
        Time.seconds(3), Time.seconds(2)
    )
    assert session.observe().editing.history.entry_count == 1
    # Both composite cards are selected; the original left pair stays primary.
    refreshed_target = router.snapshot().current_target
    assert refreshed_target is not None
    selection = router._projection.tab_projection(
        refreshed_target
    ).interaction.selection
    assert selection is not None
    assert selection.primary_clip_id == "clip-v1"
    assert selection.selected_clip_ids == (
        "clip-v1",
        right_video.id,
    )


def test_split_rejects_locked_target_and_companion_atomically(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(
        router,
        _make_project("Split Locked", linked=True),
        tmp_path / "locked.movix",
    )

    invocation = _select_and_seek(router, playhead=Time.seconds(3))
    session = _session(workspace, invocation.target)
    locked = session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(SetTrackLockEdit("track-v1", True),),
            name="Lock companion",
        )
    )
    assert locked.status is ProjectEditStatus.COMMITTED
    before = session.observe()
    ready = router.snapshot()
    locked_invocation = WorkspaceCommandInvocation(
        f"split-locked-{uuid4().hex}",
        CommandId.EDIT_SPLIT,
        ready.workspace_revision,
        target=ready.current_target,
    )

    result = router.dispatch(locked_invocation)

    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.owner_error is not None
    assert result.owner_error.code == "track_locked"
    after = session.observe()
    assert after.editing.history.entry_count == before.editing.history.entry_count
    assert after.state.project_revision == before.state.project_revision
    assert after.project.timeline.get_clip("clip-v1").timeline_range == (
        TimeRange(Time.seconds(1), Time.seconds(4))
    )
    locked_clip = after.project.timeline.get_clip("clip-v1")
    assert len(locked_clip.video_elements) == 1
    assert len(locked_clip.audio_elements) == 1


def test_split_stale_target_is_zero_effect(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(router, _make_project("Split Stale"), tmp_path / "stale.movix")

    invocation = _select_and_seek(router, playhead=Time.seconds(3))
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
    assert after.project.timeline.get_track("track-v1").items == (
        before.project.timeline.get_track("track-v1").items
    )


def test_split_undo_redo_and_save_reopen_round_trip(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project_path = tmp_path / "round_trip.movix"
    _open_project(
        router,
        _make_project("Split Round Trip", linked=True),
        project_path,
    )

    invocation = _select_and_seek(router, playhead=Time.seconds(3))
    result = router.dispatch(invocation)
    assert result.status is CommandResultStatus.EXECUTED
    session = _session(workspace, invocation.target)
    timeline = session.observe().project.timeline
    right_video = next(
        item
        for item in timeline.get_track("track-v1").items
        if item.id != "clip-v1"
    )
    assert len(right_video.video_elements) == 1
    assert len(right_video.audio_elements) == 1

    undo = router.dispatch(
        WorkspaceCommandInvocation(
            f"undo-{uuid4().hex}",
            CommandId.EDIT_UNDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert undo.status is CommandResultStatus.EXECUTED
    undone_clip = session.observe().project.timeline.get_clip("clip-v1")
    assert len(undone_clip.video_elements) == 1
    assert len(undone_clip.audio_elements) == 1

    redo = router.dispatch(
        WorkspaceCommandInvocation(
            f"redo-{uuid4().hex}",
            CommandId.EDIT_REDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert redo.status is CommandResultStatus.EXECUTED
    assert session.observe().project.timeline.get_clip(right_video.id).timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(2))
    )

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
    assert reopened_timeline.get_clip("clip-v1").timeline_range == (
        TimeRange(Time.seconds(1), Time.seconds(2))
    )
    assert reopened_timeline.get_clip(right_video.id).timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(2))
    )
    assert reopened.observe().state.is_dirty is False
