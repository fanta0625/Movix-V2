"""Integration and regression tests for Timeline Track Add/Remove."""

from __future__ import annotations

import tempfile
from fractions import Fraction
from pathlib import Path
from uuid import uuid4

import pytest

from movix.app import (
    AddTrackCommandPayload,
    CommandId,
    CommandResultStatus,
    ProjectSession,
    RemoveTrackCommandPayload,
    TimelineEditCoordinator,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.app.project_session import (
    DocumentSourceKind,
    _StageProjectSessionRequest,
    _stage_project_session,
)
from movix.core import (
    CaptionCue,
    FrameRate,
    Project,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core import PROJECT_JSON_SCHEMA
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.editing import (
    AddTrackEdit,
    ProjectEditStatus,
    ProjectEditingErrorCode,
    RemoveTrackEdit,
)
from tests.core.support import insert_caption_track


def _document_path(suffix: str) -> Path:
    """Return an absolute document path on the host file system.

    ``ProjectSession`` requires an absolute path, so the harness must not
    hardcode a Windows drive letter: ``E:/projects/x.movix`` is relative on
    POSIX and would be rejected before the edit under test ever runs.
    """

    return (Path(tempfile.gettempdir()) / f"movix-track-add-{suffix}.movix").resolve()


def stage_session(
    *,
    suffix: str = "a",
    project: Project | None = None,
):
    project = project if project is not None else make_project_with_tracks()
    snapshot = create_project_semantic_snapshot(project)
    request = _StageProjectSessionRequest(
        operation_id=f"stage-{suffix}",
        session_id=f"session-{suffix}",
        project=project,
        semantic_snapshot=snapshot,
        source_kind=DocumentSourceKind.CANONICAL,
        source_schema=PROJECT_JSON_SCHEMA,
        path=_document_path(suffix),
        saved_baseline=snapshot,
    )
    staged = _stage_project_session(request)
    publication = staged._consume_for_workspace_commit(
        operation_id=f"stage-{suffix}"
    )
    return project, publication.session


def make_project_with_tracks() -> Project:
    project = Project.create(
        name="Track Test Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    return project


def make_project_with_clip() -> Project:
    project = make_project_with_tracks()
    editor = project.edit_timeline(project.timeline.id)
    insert_caption_track(
        editor,
        track_id="track-s1",
        name="S1",
        cues=(
            CaptionCue(
                "cue-1",
                "Title",
                TimeRange(Time.seconds(0), Time.seconds(5)),
            ),
        ),
    )
    return project


def test_coordinator_add_media_tracks_default_names_and_positions() -> None:
    _, session = stage_session(project=make_project_with_tracks())
    coordinator = TimelineEditCoordinator(project_session=session)
    initial = coordinator.observe()
    assert len(initial.project.timeline.tracks) == 2
    assert [t.name for t in initial.project.timeline.tracks] == ["V1", "A1"]

    # 1. Add a Media track without an explicit name -> defaults to "M1", appended.
    result_v = coordinator.add_track(TrackKind.MEDIA)
    assert result_v.status is ProjectEditStatus.COMMITTED
    after_v = coordinator.observe()
    tracks_v = after_v.project.timeline.tracks
    assert len(tracks_v) == 3
    assert [t.name for t in tracks_v] == ["V1", "A1", "M1"]
    assert tracks_v[2].kind is TrackKind.MEDIA
    assert after_v.state.is_dirty
    assert after_v.editing.history.entry_count == 1
    assert after_v.editing.history.cursor == 1

    # 2. Add a second Media track without an explicit name -> defaults to "M2".
    result_a = coordinator.add_track(TrackKind.MEDIA)
    assert result_a.status is ProjectEditStatus.COMMITTED
    after_a = coordinator.observe()
    tracks_a = after_a.project.timeline.tracks
    assert len(tracks_a) == 4
    assert [t.name for t in tracks_a] == ["V1", "A1", "M1", "M2"]
    assert tracks_a[3].kind is TrackKind.MEDIA
    assert after_a.editing.history.entry_count == 2
    assert after_a.editing.history.cursor == 2

    # 3. Undo both additions
    session.editing.undo(expected=after_a.editing.version)
    after_undo_1 = coordinator.observe()
    assert [t.name for t in after_undo_1.project.timeline.tracks] == ["V1", "A1", "M1"]

    session.editing.undo(expected=after_undo_1.editing.version)
    after_undo_2 = coordinator.observe()
    assert [t.name for t in after_undo_2.project.timeline.tracks] == ["V1", "A1"]
    assert not after_undo_2.state.is_dirty

    # 4. Redo additions
    session.editing.redo(expected=after_undo_2.editing.version)
    after_redo_1 = coordinator.observe()
    assert [t.name for t in after_redo_1.project.timeline.tracks] == ["V1", "A1", "M1"]

    session.editing.redo(expected=after_redo_1.editing.version)
    after_redo_2 = coordinator.observe()
    assert [t.name for t in after_redo_2.project.timeline.tracks] == ["V1", "A1", "M1", "M2"]
    assert after_redo_2.state.is_dirty


def test_coordinator_remove_empty_track_and_undo_redo() -> None:
    _, session = stage_session(project=make_project_with_tracks())
    coordinator = TimelineEditCoordinator(project_session=session)

    # Add M1 then remove V1 (empty)
    coordinator.add_track(TrackKind.MEDIA)
    assert [t.name for t in coordinator.observe().project.timeline.tracks] == ["V1", "A1", "M1"]

    result = coordinator.remove_track("track-v1")
    assert result.status is ProjectEditStatus.COMMITTED
    after_remove = coordinator.observe()
    assert [t.name for t in after_remove.project.timeline.tracks] == ["A1", "M1"]
    assert after_remove.editing.history.entry_count == 2

    # Undo removal restores V1
    session.editing.undo(expected=after_remove.editing.version)
    after_undo = coordinator.observe()
    assert [t.name for t in after_undo.project.timeline.tracks] == ["V1", "A1", "M1"]

    # Redo removal removes V1 again
    session.editing.redo(expected=after_undo.editing.version)
    after_redo = coordinator.observe()
    assert [t.name for t in after_redo.project.timeline.tracks] == ["A1", "M1"]


def test_coordinator_remove_non_empty_track_rejected_atomically() -> None:
    _, session = stage_session(project=make_project_with_clip())
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()
    assert len(before.project.timeline.get_track("track-s1").caption_cues) == 1

    # Attempt to remove track-s1 which owns a caption cue
    result = coordinator.remove_track("track-s1")
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == "entity_in_use"

    after = coordinator.observe()
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing.history.entry_count == before.editing.history.entry_count
    assert after.editing.history.cursor == before.editing.history.cursor
    assert after.state.is_dirty == before.state.is_dirty
    assert after.state.project_revision == before.state.project_revision


def test_coordinator_stale_revision_protection() -> None:
    _, session = stage_session(project=make_project_with_tracks())
    coordinator = TimelineEditCoordinator(project_session=session)
    initial_version = coordinator.observe().editing.version

    # Advance revision
    coordinator.add_track(TrackKind.MEDIA)

    # Attempt add with stale version
    stale_add = coordinator.add_track(TrackKind.MEDIA, expected=initial_version)
    assert stale_add.status is ProjectEditStatus.REJECTED
    assert stale_add.error is not None
    assert stale_add.error.code is ProjectEditingErrorCode.PROJECT_STALE

    # Attempt remove with stale version
    stale_remove = coordinator.remove_track("track-v1", expected=initial_version)
    assert stale_remove.status is ProjectEditStatus.REJECTED
    assert stale_remove.error is not None
    assert stale_remove.error.code is ProjectEditingErrorCode.PROJECT_STALE


def test_multi_tab_strict_isolation(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)

    path_a = tmp_path / "tab_a.movix"
    path_b = tmp_path / "tab_b.movix"

    workspace.new_project(
        app_new_request("Project A", path_a, router.snapshot().workspace_revision)
    )
    workspace.new_project(
        app_new_request("Project B", path_b, router.snapshot().workspace_revision)
    )

    tab_a = workspace.observe().tabs[0]
    tab_b = workspace.observe().tabs[1]

    session_a = workspace.get_project_session(tab_id=tab_a.tab_id, session_id=tab_a.session_id)
    session_b = workspace.get_project_session(tab_id=tab_b.tab_id, session_id=tab_b.session_id)

    coordinator_a = TimelineEditCoordinator(project_session=session_a)
    coordinator_b = TimelineEditCoordinator(project_session=session_b)

    # Add track in Tab A
    res_a = coordinator_a.add_track(TrackKind.MEDIA, name="V_Custom")
    assert res_a.status is ProjectEditStatus.COMMITTED

    # Tab A has new track; Tab B must NOT have it
    tracks_a = [t.name for t in coordinator_a.observe().project.timeline.tracks]
    tracks_b = [t.name for t in coordinator_b.observe().project.timeline.tracks]
    assert "V_Custom" in tracks_a
    assert "V_Custom" not in tracks_b

    # Tab A is dirty; Tab B must NOT be dirty
    assert session_a.observe().state.is_dirty
    assert not session_b.observe().state.is_dirty

    # Undo in Tab A does not affect Tab B
    session_a.editing.undo(expected=session_a.observe().editing.version)
    assert "V_Custom" not in [t.name for t in coordinator_a.observe().project.timeline.tracks]
    assert not session_a.observe().state.is_dirty
    assert not session_b.observe().state.is_dirty


def test_save_and_reopen_track_add_remove_round_trip(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)

    project_path = tmp_path / "round_trip.movix"
    workspace.new_project(
        app_new_request("RoundTrip", project_path, router.snapshot().workspace_revision)
    )
    tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(tab_id=tab.tab_id, session_id=tab.session_id)
    coordinator = TimelineEditCoordinator(project_session=session)

    # Add V1 and A1
    coordinator.add_track(TrackKind.MEDIA, name="Video 1", track_id="t-v1")
    coordinator.add_track(TrackKind.MEDIA, name="Audio 1", track_id="t-a1")

    # Save via Router
    target = router.snapshot().current_target
    assert target is not None
    from movix.app import SaveWorkspaceProjectRequest
    inv_save = WorkspaceCommandInvocation(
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
    save_res = router.dispatch(inv_save)
    assert save_res.status is CommandResultStatus.EXECUTED
    assert not session.observe().state.is_dirty

    # Close and reopen in a fresh workspace
    fresh_workspace = Workspace()
    from movix.app import OpenWorkspaceProjectRequest, WorkspaceLifecycleResultStatus
    open_res = fresh_workspace.open_project(
        OpenWorkspaceProjectRequest(
            project_path,
            fresh_workspace.observe().workspace_revision,
        )
    )
    assert open_res.status is WorkspaceLifecycleResultStatus.COMMITTED
    reopened_tab = fresh_workspace.observe().tabs[0]
    reopened_session = fresh_workspace.get_project_session(
        tab_id=reopened_tab.tab_id,
        session_id=reopened_tab.session_id,
    )

    reopened_tracks = reopened_session.observe().project.timeline.tracks
    assert len(reopened_tracks) == 2
    assert reopened_tracks[0].id == "t-v1"
    assert reopened_tracks[0].name == "Video 1"
    assert reopened_tracks[0].kind is TrackKind.MEDIA
    assert reopened_tracks[1].id == "t-a1"
    assert reopened_tracks[1].name == "Audio 1"
    assert reopened_tracks[1].kind is TrackKind.MEDIA


def test_router_dispatch_add_and_remove_track(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project_path = tmp_path / "router_test.movix"
    workspace.new_project(
        app_new_request("RouterTest", project_path, router.snapshot().workspace_revision)
    )
    target = router.snapshot().current_target
    assert target is not None

    # 1. Dispatch EDIT_ADD_TRACK
    inv_add = WorkspaceCommandInvocation(
        f"inv-{uuid4().hex}",
        CommandId.EDIT_ADD_TRACK,
        router.snapshot().workspace_revision,
        target=target,
        payload=AddTrackCommandPayload(kind=TrackKind.MEDIA, name="V_Router"),
    )
    result_add = router.dispatch(inv_add)
    assert result_add.status is CommandResultStatus.EXECUTED
    assert result_add.project_edit_result is not None
    assert result_add.project_edit_result.status is ProjectEditStatus.COMMITTED

    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    timeline_tracks = session.observe().project.timeline.tracks
    assert any(t.name == "V_Router" for t in timeline_tracks)
    new_track_id = next(t.id for t in timeline_tracks if t.name == "V_Router")

    # 2. Dispatch EDIT_REMOVE_TRACK
    fresh_target = router.snapshot().current_target
    assert fresh_target is not None
    inv_remove = WorkspaceCommandInvocation(
        f"inv-{uuid4().hex}",
        CommandId.EDIT_REMOVE_TRACK,
        router.snapshot().workspace_revision,
        target=fresh_target,
        payload=RemoveTrackCommandPayload(track_id=new_track_id),
    )
    result_remove = router.dispatch(inv_remove)
    assert result_remove.status is CommandResultStatus.EXECUTED
    assert result_remove.project_edit_result is not None
    assert result_remove.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert not any(t.id == new_track_id for t in session.observe().project.timeline.tracks)


def test_add_tracks_default_media_names_append_in_order() -> None:
    _, session = stage_session(project=make_project_with_tracks())
    coordinator = TimelineEditCoordinator(project_session=session)
    # Initial: V1, A1; every added Media Track takes the next "M#" name.
    coordinator.add_track(TrackKind.MEDIA)
    coordinator.add_track(TrackKind.MEDIA)
    coordinator.add_track(TrackKind.MEDIA)
    coordinator.add_track(TrackKind.MEDIA)

    tracks = coordinator.observe().project.timeline.tracks
    assert [t.name for t in tracks] == ["V1", "A1", "M1", "M2", "M3", "M4"]
    assert [t.kind for t in tracks] == [TrackKind.MEDIA] * 6


def test_remove_nonexistent_track_reports_entity_not_found() -> None:
    _, session = stage_session(project=make_project_with_tracks())
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.remove_track("non-existent-track-id")
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == "entity_not_found"


def app_new_request(name: str, path: Path, revision: int):
    from movix.app import NewWorkspaceProjectRequest
    return NewWorkspaceProjectRequest(
        project_name=name,
        sequence_name="Main",
        timeline_name="Timeline",
        target=path,
        replace_existing=True,
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
        expected_workspace_revision=revision,
    )
