"""Router-level constant speed and freeze-frame commands (``TE-UC-*``).

Owner: ``tests.app``. The two Clip time-map commands must reach the unified
``ProjectSession`` history through the single Router, produce exactly one
transaction, and stay inside the app-owned identity boundary: the UI never
mints Project identity, and every rejection leaves Project/revision untouched.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from movix.core import Time

from movix.app.workspace_commands import (
    CommandId,
    CreateFreezeFrameCommandPayload,
    SetClipSpeedCommandPayload,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from tests.app.test_workspace_commands import _open_compiled


def test_set_clip_speed_command_commits_one_transaction(tmp_path: Path) -> None:
    from movix.app import Workspace
    from movix.app.workspace_commands import WorkspaceCommandRouter

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "speed.movix").resolve())
    tab = workspace.observe().tabs[0]
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    project = session.observe().project
    clip_id = project.timeline.clips[0].id
    speed = Fraction(2)

    result = router.dispatch(
        WorkspaceCommandInvocation(
            "set-speed",
            CommandId.EDIT_SET_CLIP_SPEED,
            router.snapshot().workspace_revision,
            target=target,
            payload=SetClipSpeedCommandPayload(clip_id, speed),
        )
    )

    assert result.status.value == "executed"
    observation = session.observe()
    assert observation.project.timeline.get_clip(clip_id).speed == speed
    assert observation.editing.history.entry_count == 1

    undo = session.editing.undo(expected=observation.editing.version)
    assert undo.status.value == "committed"
    assert session.observe().project.timeline.get_clip(clip_id).speed == 1


def test_create_freeze_frame_command_mints_identity_and_commits(
    tmp_path: Path,
) -> None:
    from movix.app import Workspace

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "freeze.movix").resolve())
    tab = workspace.observe().tabs[0]
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    project = session.observe().project
    rate = project.sequence.program_settings.edit_rate
    clip = project.timeline.clips[0]
    at = clip.timeline_range.start + Time.frames(5, rate)
    assert at < clip.timeline_range.end

    result = router.dispatch(
        WorkspaceCommandInvocation(
            "create-freeze",
            CommandId.EDIT_CREATE_FREEZE_FRAME,
            router.snapshot().workspace_revision,
            target=target,
            payload=CreateFreezeFrameCommandPayload(
                clip.id,
                at,
                Time.frames(5, rate),
            ),
        )
    )

    assert result.status.value == "executed"
    observation = session.observe()
    freezes = [item for item in observation.project.timeline.clips if item.is_freeze]
    assert len(freezes) == 1
    assert observation.editing.history.entry_count == 1
