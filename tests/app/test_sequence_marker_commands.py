"""Application integration tests for sequence marker command routing."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from movix.app import (
    AddMarkerCommandPayload,
    CommandId,
    CommandResultStatus,
    DeleteMarkerCommandPayload,
    MoveMarkerCommandPayload,
    OpenWorkspaceProjectRequest,
    RecolorMarkerCommandPayload,
    RenameMarkerCommandPayload,
    SaveWorkspaceProjectRequest,
    TimelineEditCoordinator,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    WorkspaceLifecycleResultStatus,
)
from movix.core import MarkerColor, Time
from tests.app.test_track_add_remove import app_new_request, make_project_with_tracks


def _dispatch(router: WorkspaceCommandRouter, command_id, payload):
    target = router.snapshot().current_target
    assert target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"inv-{uuid4().hex}",
            command_id,
            router.snapshot().workspace_revision,
            target=target,
            payload=payload,
        )
    )


def _stage(tmp_path: Path, name: str = "markers"):
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    path = tmp_path / f"{name}.movix"
    workspace.new_project(
        app_new_request(name, path, router.snapshot().workspace_revision)
    )
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    return workspace, router, session, path


def test_router_dispatches_all_marker_commands(tmp_path: Path) -> None:
    _, router, session, _ = _stage(tmp_path)

    added = _dispatch(
        router,
        CommandId.EDIT_ADD_MARKER,
        AddMarkerCommandPayload(Time.seconds(1), "Cue", MarkerColor.GREEN),
    )
    assert added.status is CommandResultStatus.EXECUTED
    markers = session.observe().project.sequence.markers
    assert len(markers) == 1
    marker_id = markers[0].id
    assert markers[0].name == "Cue"
    assert markers[0].color is MarkerColor.GREEN

    renamed = _dispatch(
        router,
        CommandId.EDIT_RENAME_MARKER,
        RenameMarkerCommandPayload(marker_id, "Review"),
    )
    assert renamed.status is CommandResultStatus.EXECUTED
    assert session.observe().project.sequence.markers[0].name == "Review"

    recolored = _dispatch(
        router,
        CommandId.EDIT_RECOLOR_MARKER,
        RecolorMarkerCommandPayload(marker_id, MarkerColor.RED),
    )
    assert recolored.status is CommandResultStatus.EXECUTED
    assert session.observe().project.sequence.markers[0].color is MarkerColor.RED

    moved = _dispatch(
        router,
        CommandId.EDIT_MOVE_MARKER,
        MoveMarkerCommandPayload(marker_id, Time.seconds(5)),
    )
    assert moved.status is CommandResultStatus.EXECUTED
    assert session.observe().project.sequence.markers[0].time == Time.seconds(5)

    deleted = _dispatch(
        router,
        CommandId.EDIT_DELETE_MARKER,
        DeleteMarkerCommandPayload(marker_id),
    )
    assert deleted.status is CommandResultStatus.EXECUTED
    assert session.observe().project.sequence.markers == ()
    assert session.observe().editing.history.entry_count == 5
    # The current content again equals the saved baseline, so dirty is derived
    # from snapshot equivalence rather than the history cursor.
    assert not session.observe().state.is_dirty


def test_marker_command_rejects_stale_target(tmp_path: Path) -> None:
    _, router, session, _ = _stage(tmp_path)
    target = router.snapshot().current_target
    assert target is not None
    # A second, independent commit invalidates the captured target revision.
    _dispatch(
        router,
        CommandId.EDIT_ADD_MARKER,
        AddMarkerCommandPayload(Time.seconds(1), "A"),
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"inv-{uuid4().hex}",
            CommandId.EDIT_ADD_MARKER,
            router.snapshot().workspace_revision,
            target=target,
            payload=AddMarkerCommandPayload(Time.seconds(2), "B"),
        )
    )
    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert len(session.observe().project.sequence.markers) == 1


def test_marker_command_missing_marker_is_owner_error(tmp_path: Path) -> None:
    _, router, session, _ = _stage(tmp_path)
    result = _dispatch(
        router,
        CommandId.EDIT_MOVE_MARKER,
        MoveMarkerCommandPayload("missing", Time.seconds(1)),
    )
    assert result.status is CommandResultStatus.OWNER_ERROR
    assert session.observe().project.sequence.markers == ()


def test_markers_survive_save_and_reopen(tmp_path: Path) -> None:
    workspace, router, session, path = _stage(tmp_path)
    _dispatch(
        router,
        CommandId.EDIT_ADD_MARKER,
        AddMarkerCommandPayload(Time.seconds(2), "Chapter", MarkerColor.VIOLET),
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

    fresh = Workspace()
    opened = fresh.open_project(
        OpenWorkspaceProjectRequest(path, fresh.observe().workspace_revision)
    )
    assert opened.status is WorkspaceLifecycleResultStatus.COMMITTED
    tab = fresh.observe().tabs[0]
    reopened = fresh.get_project_session(tab_id=tab.tab_id, session_id=tab.session_id)
    markers = reopened.observe().project.sequence.markers
    assert len(markers) == 1
    assert markers[0].time == Time.seconds(2)
    assert markers[0].name == "Chapter"
    assert markers[0].color is MarkerColor.VIOLET
    assert reopened.observe().state.is_dirty is False


def test_markers_are_isolated_per_tab(tmp_path: Path) -> None:
    workspace, router, session, _ = _stage(tmp_path, "first")
    _dispatch(
        router,
        CommandId.EDIT_ADD_MARKER,
        AddMarkerCommandPayload(Time.seconds(1), "First"),
    )
    other_path = tmp_path / "second.movix"
    workspace.new_project(
        app_new_request("second", other_path, router.snapshot().workspace_revision)
    )
    target = router.snapshot().current_target
    assert target is not None
    other = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    assert other.observe().project.sequence.markers == ()
    assert len(session.observe().project.sequence.markers) == 1


def test_coordinator_add_marker_is_one_transaction() -> None:
    from tests.app.test_track_add_remove import stage_session

    _, session = stage_session(project=make_project_with_tracks())
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()
    result = coordinator.add_sequence_marker(
        time=Time.seconds(1),
        name="Cue",
    )
    assert result.status.value == "committed"
    after = coordinator.observe()
    assert len(after.project.sequence.markers) == 1
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.editing.history.entry_count == 1
    assert after.state.is_dirty


def test_add_marker_payload_validation() -> None:
    with pytest.raises(ValueError):
        AddMarkerCommandPayload(Time.seconds(1), "  ")
    with pytest.raises(ValueError):
        AddMarkerCommandPayload(Time(-1, 25), "A")
    with pytest.raises(TypeError):
        AddMarkerCommandPayload(Time.seconds(1), "A", "red")  # type: ignore[arg-type]
