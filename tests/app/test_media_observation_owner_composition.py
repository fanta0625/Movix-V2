from __future__ import annotations

from movix.app import (
    ExitWorkspaceRequest,
    Workspace,
    WorkspaceLifecycleResultStatus,
    WorkspaceStatus,
)


def test_workspace_owns_one_media_observation_owner_and_closes_it() -> None:
    workspace = Workspace()
    owner = workspace.media_observation_owner

    assert owner is workspace.media_observation_owner
    assert not owner.closed
    result = workspace.exit_workspace(
        ExitWorkspaceRequest(workspace.observe().workspace_revision)
    )

    assert result.status is WorkspaceLifecycleResultStatus.COMMITTED
    assert result.workspace_state.status is WorkspaceStatus.CLOSED
    assert owner.closed
