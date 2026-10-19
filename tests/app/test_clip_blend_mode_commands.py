"""Workspace command routing for Clip blend mode.

Owner: ``movix.app``. The target Clip is explicit, the request is bound to the
current Project revision and the command commits exactly one history entry via
the shared editing engine. Locked/stale/no-op submissions keep zero side effects.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.app import (
    CommandId,
    CommandResultStatus,
    SetClipBlendModeCommandPayload,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.core import ClipBlendMode
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    SetTrackLockEdit,
)
from tests.app.test_workspace_commands import _open_compiled


def _open(tmp_path: Path):
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, tmp_path / "blend-commands.movix")
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id, session_id=target.session_id
    )
    project = session.observe().project
    clip_id = next(
        clip.id
        for track in project.timeline.tracks
        for clip in track.items
        if clip.compositing is not None
    )
    track_id = project.timeline.find_track_for_clip(clip_id).id
    return workspace, router, session, clip_id, track_id


def _dispatch(router, payload, *, command_id=CommandId.EDIT_SET_CLIP_BLEND_MODE):
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"{command_id.value}-{snapshot.command_revision}",
            command_id,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=payload,
        )
    )


def test_blend_command_commits_one_entry_and_repeats_as_no_op(tmp_path: Path) -> None:
    _, router, session, clip_id, _ = _open(tmp_path)
    before = session.observe()

    committed = _dispatch(
        router, SetClipBlendModeCommandPayload(clip_id, ClipBlendMode.MULTIPLY)
    )
    assert committed.status is CommandResultStatus.EXECUTED
    assert committed.project_edit_result is not None
    assert committed.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    compositing = after.project.timeline.get_clip(clip_id).compositing
    assert compositing is not None
    assert compositing.blend_mode is ClipBlendMode.MULTIPLY
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.editing.history.entry_count == 1
    assert after.state.is_dirty

    repeated = _dispatch(
        router, SetClipBlendModeCommandPayload(clip_id, ClipBlendMode.MULTIPLY)
    )
    assert repeated.status is CommandResultStatus.EXECUTED
    assert repeated.project_edit_result is not None
    assert repeated.project_edit_result.status is ProjectEditStatus.NO_OP
    assert session.observe().editing == after.editing
    assert session.observe().state == after.state


def test_stale_dispatch_and_locked_track_are_zero_side_effect(tmp_path: Path) -> None:
    _, router, session, clip_id, track_id = _open(tmp_path)
    stale_snapshot = router.snapshot()
    _dispatch(
        router, SetClipBlendModeCommandPayload(clip_id, ClipBlendMode.SCREEN)
    )
    after_first = session.observe()

    stale = router.dispatch(
        WorkspaceCommandInvocation(
            "blend-stale",
            CommandId.EDIT_SET_CLIP_BLEND_MODE,
            stale_snapshot.workspace_revision,
            target=stale_snapshot.current_target,
            payload=SetClipBlendModeCommandPayload(
                clip_id, ClipBlendMode.OVERLAY
            ),
        )
    )
    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    assert session.observe().editing == after_first.editing

    locked = session.editing.execute(
        ProjectEditRequest(
            expected=session.observe().editing.version,
            operations=(SetTrackLockEdit(track_id, True),),
            name="Lock track",
        )
    )
    assert locked.status is ProjectEditStatus.COMMITTED
    locked_observation = session.observe()
    rejected = _dispatch(
        router, SetClipBlendModeCommandPayload(clip_id, ClipBlendMode.OVERLAY)
    )
    # The editing owner rejects the locked Track after the Router has already
    # accepted the invocation, so the typed result is OWNER_ERROR.
    assert rejected.status is CommandResultStatus.OWNER_ERROR
    assert rejected.owner_error is not None
    after = session.observe()
    assert after.editing == locked_observation.editing
    assert after.state == locked_observation.state
    assert (
        after.project.timeline.get_clip(clip_id).compositing.blend_mode
        is ClipBlendMode.SCREEN
    )


def test_payload_rejects_non_token_values() -> None:
    with pytest.raises(TypeError):
        SetClipBlendModeCommandPayload("clip", "multiply")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        SetClipBlendModeCommandPayload("", ClipBlendMode.NORMAL)
