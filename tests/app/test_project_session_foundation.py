from __future__ import annotations

import inspect
from dataclasses import FrozenInstanceError, fields, replace
from fractions import Fraction
from pathlib import Path

import pytest

import movix.app as app
import movix.core as core
import movix.editing as editing
import movix.app.project_session as session_module
from movix.app.project_storage import (
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
)
from movix.core import FrameRate, Time, TimeRange, TrackKind
from movix.core._project_semantic_snapshot import create_project_semantic_snapshot
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core._target_project import _TargetProject
from movix.editing.project_edits import (
    MoveClipEdit,
    ProjectEditRequest,
    ReorderTrackEdit,
    RenameTrackEdit,
    ReplaceProgramSettingsEdit,
)
from movix.editing.project_result import ProjectEditingErrorCode, ProjectEditStatus
from movix.editing._project_history import PreparedProjectCommit
from movix.app.timeline_editing import TimelineEditCoordinator


def settings(*, width: int = 1_920) -> ProgramSettings:
    return ProgramSettings(
        FrameRate(30, 1),
        ProgramCanvas(width, 1_080, Fraction(1, 1)),
    )


def make_project(*, suffix: str = "a") -> _TargetProject:
    project = _TargetProject.create(
        name=f"Project {suffix}",
        sequence_name=f"Sequence {suffix}",
        timeline_name=f"Timeline {suffix}",
        program_settings=settings(),
        project_id=f"project-{suffix}",
        sequence_id=f"sequence-{suffix}",
        timeline_id=f"timeline-{suffix}",
    )
    editor = project.edit_timeline(project.timeline.id)
    track = editor.add_track(
        track_id=f"track-{suffix}",
        name="Titles",
        kind=TrackKind.SUBTITLE,
    )
    editor.insert_text_clip(
        track_id=track.id,
        text="Title",
        timeline_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id=f"clip-{suffix}",
        name="Title",
    )
    return project


def make_reorder_project(*, suffix: str = "reorder") -> _TargetProject:
    project = make_project(suffix=suffix)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id=f"track-{suffix}-s2",
        name="Titles 2",
        kind=TrackKind.SUBTITLE,
    )
    editor.add_track(
        track_id=f"track-{suffix}-s3",
        name="Titles 3",
        kind=TrackKind.SUBTITLE,
    )
    return project


def stage_session(
    *,
    suffix: str = "a",
    project: _TargetProject | None = None,
    source_kind: session_module.DocumentSourceKind = session_module.DocumentSourceKind.CANONICAL,
):
    project = project if project is not None else make_project(suffix=suffix)
    snapshot = create_project_semantic_snapshot(project)
    source_schema = (
        "movix.project.v0.4"
        if source_kind is session_module.DocumentSourceKind.CANONICAL
        else "movix.recovery.v0.1"
    )
    request = session_module._StageProjectSessionRequest(
        operation_id=f"stage-{suffix}",
        session_id=f"session-{suffix}",
        project=project,
        semantic_snapshot=snapshot,
        source_kind=source_kind,
        source_schema=source_schema,
        path=Path(f"E:/projects/{suffix}.movix"),
        saved_baseline=(
            None
            if source_kind is session_module.DocumentSourceKind.RECOVERED
            else snapshot
        ),
    )
    staged = session_module._stage_project_session(request)
    publication = staged._consume_for_workspace_commit(
        operation_id=f"stage-{suffix}"
    )
    return project, publication.session


def edit_settings(session, *, width: int = 1_280):
    expected = session.editing.observe().version
    return session.editing.execute(
        ProjectEditRequest(
            expected=expected,
            operations=(ReplaceProgramSettingsEdit(settings(width=width)),),
            name="Resize canvas",
            transaction_id=f"settings-{width}",
        )
    )


def test_staged_factory_accepts_only_matching_target_project_and_core_snapshot() -> None:
    project = make_project()
    snapshot = create_project_semantic_snapshot(project)
    request = session_module._StageProjectSessionRequest(
        "stage-a",
        "session-a",
        project,
        snapshot,
        session_module.DocumentSourceKind.CANONICAL,
        "movix.project.v0.4",
        Path("E:/projects/a.movix"),
        snapshot,
    )
    staged = session_module._stage_project_session(request)
    assert staged.session.observe().state.project_revision == 0
    publication = staged._consume_for_workspace_commit(operation_id="stage-a")
    assert publication.session.session_id == "session-a"
    with pytest.raises(RuntimeError):
        staged._consume_for_workspace_commit(operation_id="stage-a")

    with pytest.raises(TypeError):
        session_module.ProjectSession()  # type: ignore[call-arg]
    with pytest.raises(TypeError, match="target Project"):
        session_module._stage_project_session(
            session_module._StageProjectSessionRequest(
                "stage-b",
                "session-b",
                object(),  # type: ignore[arg-type]
                snapshot,
                session_module.DocumentSourceKind.CANONICAL,
                "movix.project.v0.4",
                Path("E:/projects/b.movix"),
                snapshot,
            )
        )
    other = make_project(suffix="other")
    with pytest.raises(ValueError, match="must match"):
        session_module._stage_project_session(
            session_module._StageProjectSessionRequest(
                "stage-c",
                "session-c",
                project,
                create_project_semantic_snapshot(other),
                session_module.DocumentSourceKind.CANONICAL,
                "movix.project.v0.4",
                Path("E:/projects/c.movix"),
                snapshot,
            )
        )
    with pytest.raises(ValueError, match="absolute"):
        session_module._stage_project_session(
            session_module._StageProjectSessionRequest(
                "stage-d",
                "session-d",
                project,
                snapshot,
                session_module.DocumentSourceKind.CANONICAL,
                "movix.project.v0.4",
                Path("relative.movix"),
                snapshot,
            )
        )


@pytest.mark.parametrize(
    ("source_kind", "source_schema", "baseline_kind", "expected_dirty"),
    (
        (
            session_module.DocumentSourceKind.CANONICAL,
            "movix.project.v0.4",
            "current",
            False,
        ),
        (
            session_module.DocumentSourceKind.RECOVERED,
            "movix.recovery.v0.1",
            "none",
            True,
        ),
    ),
)
def test_staged_factory_enforces_every_legal_source_baseline_combination(
    source_kind,
    source_schema,
    baseline_kind,
    expected_dirty,
) -> None:
    project = make_project()
    snapshot = create_project_semantic_snapshot(project)
    baseline = snapshot if baseline_kind == "current" else None
    staged = session_module._stage_project_session(
        session_module._StageProjectSessionRequest(
            "stage-source",
            "session-source",
            project,
            snapshot,
            source_kind,
            source_schema,
            Path("E:/projects/source.movix"),
            baseline,
        )
    )
    observation = staged.session.observe()
    assert observation.state.is_dirty is expected_dirty
    assert observation.state.source_kind is source_kind
    assert observation.state.source_schema == source_schema


@pytest.mark.parametrize(
    ("source_kind", "source_schema", "baseline_kind", "message"),
    (
        (
            session_module.DocumentSourceKind.CANONICAL,
            "movix.project.v0.4",
            "none",
            "canonical saved_baseline",
        ),
        (
            session_module.DocumentSourceKind.CANONICAL,
            "movix.project.v0.4",
            "other",
            "canonical saved_baseline",
        ),
        (
            session_module.DocumentSourceKind.CANONICAL,
            "movix.project.v0.2",
            "current",
            "canonical source_schema",
        ),
        (
            session_module.DocumentSourceKind.RECOVERED,
            "movix.recovery.v0.1",
            "current",
            "recovered saved_baseline",
        ),
    ),
)
def test_staged_factory_rejects_every_illegal_source_baseline_combination(
    source_kind,
    source_schema,
    baseline_kind,
    message,
) -> None:
    project = make_project()
    snapshot = create_project_semantic_snapshot(project)
    baseline = (
        None
        if baseline_kind == "none"
        else snapshot
        if baseline_kind == "current"
        else create_project_semantic_snapshot(make_project(suffix="other"))
    )
    with pytest.raises(ValueError, match=message):
        session_module._stage_project_session(
            session_module._StageProjectSessionRequest(
                "stage-invalid-source",
                "session-invalid-source",
                project,
                snapshot,
                source_kind,
                source_schema,
                Path("E:/projects/invalid-source.movix"),
                baseline,
            )
        )


def test_project_session_dto_and_enum_shapes_are_frozen_exact_and_consistent() -> None:
    assert tuple(value.value for value in session_module.ProjectSessionStatus) == (
        "ready",
        "saving",
        "close_preparing",
        "closing",
        "closed",
    )
    assert tuple(
        value.value for value in session_module.ProjectSessionOperationStatus
    ) == ("committed", "no_op", "cancelled", "rejected")
    assert tuple(value.value for value in session_module.ProjectSessionErrorCode) == (
        "project_session_not_ready",
        "project_session_operation_active",
        "project_session_operation_stale",
        "project_session_project_stale",
        "project_session_save_as_required",
        "project_session_publication_plan_mismatch",
    )
    assert tuple(item.name for item in fields(session_module.ProjectSessionState)) == (
        "status",
        "session_id",
        "operation_id",
        "project_id",
        "sequence_id",
        "graph_id",
        "display_name",
        "path",
        "source_kind",
        "source_schema",
        "project_revision",
        "session_revision",
        "is_dirty",
        "last_error",
    )
    assert tuple(
        item.name for item in fields(session_module.ProjectSessionObservation)
    ) == ("state", "project", "semantic_snapshot", "editing")
    assert tuple(
        item.name for item in fields(session_module.ProjectSessionOperationResult)
    ) == ("status", "operation_id", "session_id", "observation", "error")

    _, session = stage_session()
    observation = session.observe()
    with pytest.raises(FrozenInstanceError):
        observation.state.session_revision = 1  # type: ignore[misc]
    with pytest.raises(ValueError, match="must match"):
        replace(
            observation,
            semantic_snapshot=create_project_semantic_snapshot(
                make_project(suffix="other")
            ),
        )
    with pytest.raises(ValueError, match="absolute"):
        session_module.ProjectSessionError(
            session_module.ProjectSessionErrorCode.PROJECT_STALE,
            "stale",
            "test",
            path=Path("relative.movix"),
        )
    mismatched_error = session_module.ProjectSessionError(
        session_module.ProjectSessionErrorCode.OPERATION_STALE,
        "stale",
        "test",
        operation_id="operation-a",
        path=Path("E:/projects/a.movix"),
    )
    with pytest.raises(ValueError, match="operation_id"):
        session_module.ProjectSessionOperationResult(
            session_module.ProjectSessionOperationStatus.REJECTED,
            "operation-b",
            session.session_id,
            observation,
            mismatched_error,
        )


def test_staging_and_observation_isolate_all_writable_project_aliases() -> None:
    source, session = stage_session()
    source._replace_program_settings(settings(width=640))
    first = session.observe()
    assert first.project is not None
    assert first.project.sequence.program_settings == settings()

    first.project._replace_program_settings(settings(width=800))
    second = session.observe()
    assert second.project is not None
    assert second.project.sequence.program_settings == settings()
    assert second.semantic_snapshot == create_project_semantic_snapshot(second.project)


def test_editing_facade_identity_is_stable_and_contains_only_owner_port() -> None:
    _, session = stage_session()
    facade = session.editing
    assert session.editing is facade
    assert facade.__slots__ == ("_port",)
    assert facade._port is session
    forbidden = {
        "project",
        "history",
        "baseline",
        "dirty",
        "revision",
        "observation",
        "terminal_observation",
    }
    assert forbidden.isdisjoint(facade.__slots__)


def test_execute_undo_redo_share_one_commit_gate_and_preserve_branch_rules() -> None:
    _, session = stage_session()
    committed = session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(
                MoveClipEdit("clip-a", Time.seconds(1)),
                ReplaceProgramSettingsEdit(settings(width=1_280)),
            ),
            name="Move and resize",
            transaction_id="composite-a",
        )
    )
    after_execute = session.observe()
    assert committed.status is ProjectEditStatus.COMMITTED
    assert after_execute.state.project_revision == 1
    assert after_execute.state.session_revision == 1
    assert after_execute.state.is_dirty
    assert after_execute.editing.history.cursor == 1

    undone = session.editing.undo(expected=after_execute.editing.version)
    after_undo = session.observe()
    assert undone.status is ProjectEditStatus.COMMITTED
    assert after_undo.state.project_revision == 2
    assert after_undo.editing.history.cursor == 0
    assert not after_undo.state.is_dirty

    redone = session.editing.redo(expected=after_undo.editing.version)
    after_redo = session.observe()
    assert redone.status is ProjectEditStatus.COMMITTED
    assert after_redo.state.project_revision == 3
    assert after_redo.editing.history.cursor == 1

    session.editing.undo(expected=after_redo.editing.version)
    branch = edit_settings(session, width=960)
    after_branch = session.observe()
    assert branch.status is ProjectEditStatus.COMMITTED
    assert after_branch.editing.history.entry_count == 1
    assert not after_branch.editing.history.can_redo


def test_track_rename_commits_once_and_replays_with_one_project_session_history() -> None:
    _, session = stage_session()
    before = session.observe()
    committed = session.editing.execute(
        ProjectEditRequest(
            expected=before.editing.version,
            operations=(RenameTrackEdit("track-a", "Renamed titles"),),
            name="Rename track",
            transaction_id="rename-track-a",
        )
    )
    after = session.observe()

    assert committed.status is ProjectEditStatus.COMMITTED
    assert committed.entry_id is not None
    assert after.project is not None
    assert after.project.timeline.get_track("track-a").name == "Renamed titles"
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.state.session_revision == before.state.session_revision + 1
    assert after.state.is_dirty
    assert after.editing.history.entry_count == 1
    assert after.editing.history.cursor == 1

    undone = session.editing.undo(expected=after.editing.version)
    after_undo = session.observe()
    assert undone.status is ProjectEditStatus.COMMITTED
    assert after_undo.project is not None
    assert after_undo.project.timeline.get_track("track-a").name == "Titles"
    assert after_undo.state.project_revision == after.state.project_revision + 1
    assert after_undo.editing.history.cursor == 0
    assert not after_undo.state.is_dirty

    redone = session.editing.redo(expected=after_undo.editing.version)
    after_redo = session.observe()
    assert redone.status is ProjectEditStatus.COMMITTED
    assert after_redo.project is not None
    assert after_redo.project.timeline.get_track("track-a").name == "Renamed titles"
    assert after_redo.state.project_revision == after_undo.state.project_revision + 1

    session.editing.undo(expected=after_redo.editing.version)
    branched = session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(RenameTrackEdit("track-a", "Alternate titles"),),
            name="Branch rename",
            transaction_id="rename-track-branch",
        )
    )
    branched_observation = session.observe()
    assert branched.status is ProjectEditStatus.COMMITTED
    assert branched_observation.project is not None
    assert (
        branched_observation.project.timeline.get_track("track-a").name
        == "Alternate titles"
    )
    assert branched_observation.editing.history.entry_count == 1
    assert not branched_observation.editing.history.can_redo


def test_timeline_edit_coordinator_is_the_real_track_rename_consumer() -> None:
    _, session = stage_session()
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.rename_track("track-a", "Coordinator title")

    observation = coordinator.observe()
    assert result.status is ProjectEditStatus.COMMITTED
    assert result.entry_id is not None
    assert observation.project is not None
    assert (
        observation.project.timeline.get_track("track-a").name
        == "Coordinator title"
    )
    assert observation.editing.history.entry_count == 1


def test_track_reorder_runs_through_coordinator_session_history_and_save_reopen(
    tmp_path: Path,
) -> None:
    _, session = stage_session(project=make_reorder_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()

    committed = coordinator.reorder_track("track-reorder-s3", 0)
    after = coordinator.observe()

    assert committed.status is ProjectEditStatus.COMMITTED
    assert committed.entry_id is not None
    assert after.project is not None
    assert tuple(track.id for track in after.project.timeline.tracks) == (
        "track-reorder-s3",
        "track-reorder",
        "track-reorder-s2",
    )
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.state.session_revision == before.state.session_revision + 1
    assert after.state.is_dirty
    assert after.editing.history.entry_count == 1
    assert after.editing.history.cursor == 1

    stale = session.editing.execute(
        ProjectEditRequest(
            expected=before.editing.version,
            operations=(ReorderTrackEdit("track-reorder-s2", 0),),
            name="Stale reorder",
            transaction_id="reorder-stale",
        )
    )
    assert stale.status is ProjectEditStatus.REJECTED
    assert stale.error is not None
    assert stale.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert coordinator.observe().editing.history.entry_count == 1

    undone = session.editing.undo(expected=after.editing.version)
    after_undo = coordinator.observe()
    assert undone.status is ProjectEditStatus.COMMITTED
    assert after_undo.project is not None
    assert tuple(track.id for track in after_undo.project.timeline.tracks) == (
        "track-reorder",
        "track-reorder-s2",
        "track-reorder-s3",
    )
    assert after_undo.state.project_revision == after.state.project_revision + 1
    assert after_undo.editing.history.cursor == 0
    assert not after_undo.state.is_dirty

    redone = session.editing.redo(expected=after_undo.editing.version)
    after_redo = coordinator.observe()
    assert redone.status is ProjectEditStatus.COMMITTED
    assert after_redo.project is not None
    assert tuple(track.id for track in after_redo.project.timeline.tracks) == (
        "track-reorder-s3",
        "track-reorder",
        "track-reorder-s2",
    )
    assert after_redo.state.project_revision == after_undo.state.project_revision + 1
    assert after_redo.editing.history.cursor == 1

    session.editing.undo(expected=after_redo.editing.version)
    branched = coordinator.reorder_track("track-reorder-s2", 0)
    after_branch = coordinator.observe()
    assert branched.status is ProjectEditStatus.COMMITTED
    assert after_branch.project is not None
    assert tuple(track.id for track in after_branch.project.timeline.tracks) == (
        "track-reorder-s2",
        "track-reorder",
        "track-reorder-s3",
    )
    assert after_branch.editing.history.entry_count == 1
    assert not after_branch.editing.history.can_redo

    before_cancel = coordinator.observe()
    prepared_cancel = session._prepare_save(operation_id="cancel-track-reorder")
    assert isinstance(prepared_cancel, session_module._PreparedSave)
    cancelled = session._complete_save(prepared_cancel, cancelled=True)
    after_cancel = coordinator.observe()
    assert cancelled.status is session_module.ProjectSessionOperationStatus.CANCELLED
    assert after_cancel.state.project_revision == before_cancel.state.project_revision
    assert after_cancel.editing.history == before_cancel.editing.history
    assert after_cancel.semantic_snapshot == before_cancel.semantic_snapshot
    assert after_cancel.state.is_dirty

    prepared_save = session._prepare_save(operation_id="save-track-reorder")
    assert isinstance(prepared_save, session_module._PreparedSave)
    saved = session._complete_save(prepared_save, succeeded=True)
    after_save = coordinator.observe()
    assert saved.status is session_module.ProjectSessionOperationStatus.COMMITTED
    assert after_save.state.project_revision == before_cancel.state.project_revision
    assert after_save.editing.history == before_cancel.editing.history
    assert not after_save.state.is_dirty
    assert after_save.project is not None

    path = tmp_path / "track-reorder.movix"
    after_save.project.save_json(path)
    reopened_project = _TargetProject.load_json(path)
    _, reopened_session = stage_session(
        suffix="reopened-reorder",
        project=reopened_project,
    )
    reopened = reopened_session.observe()
    assert reopened.project is not None
    assert tuple(track.id for track in reopened.project.timeline.tracks) == (
        "track-reorder-s2",
        "track-reorder",
        "track-reorder-s3",
    )
    assert reopened.state.project_revision == 0
    assert reopened.editing.history.entry_count == 0
    assert not reopened.state.is_dirty


def test_track_reorder_mixed_request_no_op_and_invalid_ordinal_are_atomic() -> None:
    _, session = stage_session(project=make_reorder_project())
    before = session.observe()

    mixed = session.editing.execute(
        ProjectEditRequest(
            expected=before.editing.version,
            operations=(
                ReorderTrackEdit("track-reorder-s3", 0),
                RenameTrackEdit("track-reorder", "Still titles"),
            ),
            name="Mixed reorder",
            transaction_id="reorder-mixed",
        )
    )
    assert mixed.status is ProjectEditStatus.REJECTED
    assert mixed.error is not None
    assert mixed.error.code is ProjectEditingErrorCode.INVALID_REQUEST
    after_mixed = session.observe()
    assert after_mixed.state == before.state
    assert after_mixed.semantic_snapshot == before.semantic_snapshot
    assert after_mixed.editing == before.editing

    no_op = session.editing.execute(
        ProjectEditRequest(
            expected=after_mixed.editing.version,
            operations=(ReorderTrackEdit("track-reorder", 0),),
            name="Equivalent reorder",
        )
    )
    assert no_op.status is ProjectEditStatus.NO_OP
    after_no_op = session.observe()
    assert after_no_op.state == after_mixed.state
    assert after_no_op.semantic_snapshot == after_mixed.semantic_snapshot
    assert after_no_op.editing == after_mixed.editing

    invalid = session.editing.execute(
        ProjectEditRequest(
            expected=after_no_op.editing.version,
            operations=(ReorderTrackEdit("track-reorder-s3", 3),),
            name="Invalid reorder",
        )
    )
    assert invalid.status is ProjectEditStatus.REJECTED
    assert invalid.error is not None
    assert invalid.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    after_invalid = session.observe()
    assert after_invalid.state == after_no_op.state
    assert after_invalid.semantic_snapshot == after_no_op.semantic_snapshot
    assert after_invalid.editing == after_no_op.editing


def test_track_rename_no_op_failure_save_and_reopen_keep_session_boundaries(
    tmp_path: Path,
) -> None:
    _, session = stage_session()
    before = session.observe()
    no_op = session.editing.execute(
        ProjectEditRequest(
            expected=before.editing.version,
            operations=(RenameTrackEdit("track-a", "Titles"),),
            name="Equivalent track name",
        )
    )
    after_no_op = session.observe()
    assert no_op.status is ProjectEditStatus.NO_OP
    assert after_no_op.state == before.state
    assert after_no_op.semantic_snapshot == before.semantic_snapshot
    assert after_no_op.editing == before.editing

    failed = session.editing.execute(
        ProjectEditRequest(
            expected=after_no_op.editing.version,
            operations=(RenameTrackEdit("missing-track", "Missing"),),
            name="Missing track",
        )
    )
    after_failure = session.observe()
    assert failed.status is ProjectEditStatus.REJECTED
    assert after_failure.state == after_no_op.state
    assert after_failure.semantic_snapshot == after_no_op.semantic_snapshot
    assert after_failure.editing == after_no_op.editing

    coordinator = TimelineEditCoordinator(project_session=session)
    rename_result = coordinator.rename_track("track-a", "Saved title")
    assert rename_result.status is ProjectEditStatus.COMMITTED
    before_cancel = session.observe()
    prepared_cancel = session._prepare_save(operation_id="cancel-track-save")
    assert isinstance(prepared_cancel, session_module._PreparedSave)
    cancelled = session._complete_save(prepared_cancel, cancelled=True)
    after_cancel = session.observe()
    assert cancelled.status is session_module.ProjectSessionOperationStatus.CANCELLED
    assert after_cancel.state.project_revision == before_cancel.state.project_revision
    assert after_cancel.editing.history == before_cancel.editing.history
    assert after_cancel.semantic_snapshot == before_cancel.semantic_snapshot
    assert after_cancel.state.is_dirty

    before_save = session.observe()
    history_before_save = before_save.editing.history
    prepared_save = session._prepare_save(operation_id="save-track-rename")
    assert isinstance(prepared_save, session_module._PreparedSave)
    save_result = session._complete_save(prepared_save, succeeded=True)
    after_save = session.observe()
    assert save_result.status is session_module.ProjectSessionOperationStatus.COMMITTED
    assert after_save.state.project_revision == before_save.state.project_revision
    assert after_save.editing.history == history_before_save
    assert not after_save.state.is_dirty
    assert after_save.project is not None

    path = tmp_path / "track-rename.movix"
    after_save.project.save_json(path)
    reopened_project = _TargetProject.load_json(path)
    _, reopened_session = stage_session(
        suffix="reopened",
        project=reopened_project,
    )
    reopened = reopened_session.observe()
    assert reopened.project is not None
    assert reopened.project.timeline.get_track("track-a").name == "Saved title"
    assert reopened.state.project_revision == 0
    assert reopened.editing.history.entry_count == 0
    assert not reopened.state.is_dirty


def test_edit_no_op_and_empty_history_rejections_leave_owner_state_unchanged() -> None:
    _, session = stage_session()
    before = session.observe()
    no_op = session.editing.execute(
        ProjectEditRequest(
            expected=before.editing.version,
            operations=(ReplaceProgramSettingsEdit(settings()),),
            name="Equivalent settings",
        )
    )
    assert no_op.status is ProjectEditStatus.NO_OP
    undo = session.editing.undo(expected=before.editing.version)
    redo = session.editing.redo(expected=before.editing.version)
    assert undo.error is not None
    assert undo.error.code is ProjectEditingErrorCode.NOTHING_TO_UNDO
    assert redo.error is not None
    assert redo.error.code is ProjectEditingErrorCode.NOTHING_TO_REDO
    after = session.observe()
    assert after.state == before.state
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing == before.editing


def test_prepared_edit_is_session_bound_and_isolation_failure_is_retryable(
    monkeypatch,
) -> None:
    _, first = stage_session(suffix="a")
    _, second = stage_session(suffix="b")
    request = ProjectEditRequest(
        expected=first.editing.observe().version,
        operations=(ReplaceProgramSettingsEdit(settings(width=1_280)),),
        name="Prepared edit",
    )
    prepared = first._prepare_execute(request)
    assert isinstance(prepared, PreparedProjectCommit)
    second_before = second.observe()
    cross = second._commit_edit(prepared)
    assert cross.status is ProjectEditStatus.REJECTED
    second_after = second.observe()
    assert second_after.state == second_before.state
    assert second_after.semantic_snapshot == second_before.semantic_snapshot

    first_before = first.observe()
    original_clone = session_module.clone_target_project

    def fail_clone(_project):
        raise ValueError("injected clone failure")

    monkeypatch.setattr(session_module, "clone_target_project", fail_clone)
    failed = first._commit_edit(prepared)
    assert failed.status is ProjectEditStatus.REJECTED
    assert failed.error is not None
    assert failed.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    monkeypatch.setattr(session_module, "clone_target_project", original_clone)
    unchanged = first.observe()
    assert unchanged.state == first_before.state
    assert unchanged.semantic_snapshot == first_before.semantic_snapshot

    committed = first._commit_edit(prepared)
    assert committed.status is ProjectEditStatus.COMMITTED


def test_tampered_prepared_settings_candidate_cannot_diverge_from_history() -> None:
    _, session = stage_session()
    before = session.observe()
    prepared = session._prepare_execute(
        ProjectEditRequest(
            expected=before.editing.version,
            operations=(ReplaceProgramSettingsEdit(settings(width=1_280)),),
            name="Prepared settings",
            transaction_id="tampered-settings",
        )
    )
    assert isinstance(prepared, PreparedProjectCommit)
    prepared.next_candidate._replace_program_settings(settings(width=640))

    rejected = session._commit_edit(prepared)
    after = session.observe()
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert rejected.error.details["reason"] == "prepared_candidate_snapshot_mismatch"
    assert after.state == before.state
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing == before.editing
    undo = session.editing.undo(expected=after.editing.version)
    assert undo.status is ProjectEditStatus.REJECTED
    assert undo.error is not None
    assert undo.error.code is ProjectEditingErrorCode.NOTHING_TO_UNDO


def test_tampered_prepared_graph_candidate_is_protected_by_same_snapshot() -> None:
    _, session = stage_session()
    before = session.observe()
    prepared = session._prepare_execute(
        ProjectEditRequest(
            expected=before.editing.version,
            operations=(MoveClipEdit("clip-a", Time.seconds(1)),),
            name="Prepared graph",
            transaction_id="tampered-graph",
        )
    )
    assert isinstance(prepared, PreparedProjectCommit)
    prepared.next_candidate.edit_timeline("timeline-a").move(
        "clip-a",
        new_start=Time.seconds(3),
    )

    rejected = session._commit_edit(prepared)
    after = session.observe()
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert after.state == before.state
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing == before.editing


def test_clean_save_is_no_op_for_canonical_source() -> None:
    _, session = stage_session()
    before = session.observe()
    result = session._prepare_save(operation_id="save-a")
    after = session.observe()
    assert isinstance(result, session_module.ProjectSessionOperationResult)
    assert result.status is session_module.ProjectSessionOperationStatus.NO_OP
    assert result.operation_id is None
    assert after.state == before.state
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing == before.editing


def test_save_success_failure_cancel_and_revision_matrix() -> None:
    _, session = stage_session()
    edit_settings(session)
    dirty = session.observe()
    project_revision = dirty.state.project_revision
    cursor = dirty.editing.history.cursor

    failed_prepared = session._prepare_save(operation_id="save-failed")
    saving = session.observe()
    assert isinstance(failed_prepared, session_module._PreparedSave)
    assert saving.state.status is session_module.ProjectSessionStatus.SAVING
    assert saving.state.session_revision == dirty.state.session_revision + 1
    error = session_module.ProjectSessionError(
        session_module.ProjectSessionErrorCode.PUBLICATION_PLAN_MISMATCH,
        "publication failed before external write",
        "save_publication",
        "save-failed",
        saving.state.path,
    )
    failed = session._complete_save(failed_prepared, error=error)
    after_failure = session.observe()
    assert failed.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert after_failure.state.is_dirty
    assert after_failure.state.project_revision == project_revision
    assert after_failure.editing.history.cursor == cursor
    assert after_failure.state.session_revision == saving.state.session_revision + 1

    cancelled_prepared = session._prepare_save(operation_id="save-cancelled")
    assert isinstance(cancelled_prepared, session_module._PreparedSave)
    cancelled = session._complete_save(cancelled_prepared, cancelled=True)
    assert cancelled.status is session_module.ProjectSessionOperationStatus.CANCELLED
    assert session.observe().state.is_dirty

    successful_prepared = session._prepare_save(operation_id="save-success")
    assert isinstance(successful_prepared, session_module._PreparedSave)
    committed = session._complete_save(successful_prepared, succeeded=True)
    clean = session.observe()
    assert committed.status is session_module.ProjectSessionOperationStatus.COMMITTED
    assert not clean.state.is_dirty
    assert clean.state.project_revision == project_revision
    assert clean.editing.history.cursor == cursor


def test_second_save_is_operation_active_without_disrupting_first_save() -> None:
    _, session = stage_session()
    edit_settings(session)
    first = session._prepare_save(operation_id="save-first")
    assert isinstance(first, session_module._PreparedSave)
    active_before = session.observe()

    second = session._prepare_save(operation_id="save-second")
    active_after = session.observe()
    assert second.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert second.operation_id == "save-second"
    assert second.error is not None
    assert second.error.code is session_module.ProjectSessionErrorCode.OPERATION_ACTIVE
    assert second.error.operation_id == "save-second"
    assert second.observation.state == active_before.state
    assert active_after.state == active_before.state
    assert active_after.semantic_snapshot == active_before.semantic_snapshot
    assert active_after.editing == active_before.editing
    competing_close = session._prepare_close(operation_id="close-during-save")
    assert competing_close.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert competing_close.error is not None
    assert competing_close.error.code is session_module.ProjectSessionErrorCode.OPERATION_ACTIVE
    assert competing_close.error.operation_id == "close-during-save"
    assert session.observe().state == active_before.state

    completed = session._complete_save(first, succeeded=True)
    assert completed.status is session_module.ProjectSessionOperationStatus.COMMITTED
    assert not session.observe().state.is_dirty


def test_mismatched_save_and_close_errors_do_not_change_active_operations() -> None:
    _, save_session = stage_session(suffix="save-error")
    edit_settings(save_session)
    prepared_save = save_session._prepare_save(operation_id="save-error-owner")
    assert isinstance(prepared_save, session_module._PreparedSave)
    save_before = save_session.observe()
    wrong_save_error = session_module.ProjectSessionError(
        session_module.ProjectSessionErrorCode.OPERATION_STALE,
        "wrong Save correlation",
        "save_commit",
        "other-save",
        save_before.state.path,
    )
    with pytest.raises(ValueError, match="Save error operation_id"):
        save_session._complete_save(prepared_save, error=wrong_save_error)
    assert save_session.observe().state == save_before.state
    save_session._complete_save(prepared_save, cancelled=True)

    _, close_session = stage_session(suffix="close-error")
    prepared_close = close_session._prepare_close(
        operation_id="close-error-owner"
    )
    assert isinstance(prepared_close, session_module._PreparedClose)
    close_before = close_session.observe()
    wrong_close_error = session_module.ProjectSessionError(
        session_module.ProjectSessionErrorCode.OPERATION_STALE,
        "wrong Close correlation",
        "close_commit",
        "other-close",
        close_before.state.path,
    )
    with pytest.raises(ValueError, match="Close error operation_id"):
        close_session._cancel_close(prepared_close, error=wrong_close_error)
    assert close_session.observe().state == close_before.state
    close_session._cancel_close(prepared_close)


def test_save_state_replacement_makes_prepared_edit_stale() -> None:
    _, session = stage_session()
    edit_settings(session, width=1_600)
    request = ProjectEditRequest(
        expected=session.editing.observe().version,
        operations=(ReplaceProgramSettingsEdit(settings(width=1_280)),),
        name="Prepared edit",
        transaction_id="prepared-edit",
    )
    prepared_edit = session._prepare_execute(request)
    assert isinstance(prepared_edit, PreparedProjectCommit)
    prepared_save = session._prepare_save(operation_id="save-a")
    assert isinstance(prepared_save, session_module._PreparedSave)
    stale = session._commit_edit(prepared_edit)
    assert stale.status is ProjectEditStatus.REJECTED
    assert stale.error is not None
    assert stale.error.code is ProjectEditingErrorCode.PROJECT_STALE
    session._complete_save(prepared_save, cancelled=True)


def test_save_during_edit_prepare_wins_final_exact_state_guard(monkeypatch) -> None:
    _, session = stage_session()
    edit_settings(session, width=1_280)
    original_prepare = session_module.prepare_project_execute
    holder = {}

    def prepare_while_saving(**kwargs):
        result = original_prepare(**kwargs)
        holder["save"] = session._prepare_save(operation_id="save-race")
        return result

    monkeypatch.setattr(session_module, "prepare_project_execute", prepare_while_saving)
    result = session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(ReplaceProgramSettingsEdit(settings(width=960)),),
            name="Racing edit",
        )
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    prepared_save = holder["save"]
    assert isinstance(prepared_save, session_module._PreparedSave)
    session._complete_save(prepared_save, cancelled=True)


def test_published_save_correlation_mismatch_is_an_invariant_not_ordinary_rejection() -> None:
    _, session = stage_session()
    edit_settings(session)
    prepared = session._prepare_save(operation_id="save-a")
    assert isinstance(prepared, session_module._PreparedSave)
    session._complete_save(prepared, cancelled=True)
    with pytest.raises(RuntimeError, match="published Save"):
        session._complete_save(prepared, succeeded=True)


def test_equivalent_detailed_error_does_not_falsely_advance_session_revision() -> None:
    _, session = stage_session(
        source_kind=session_module.DocumentSourceKind.RECOVERED,
    )
    edit_settings(session)
    first = session._prepare_save(operation_id="save-a")
    first_revision = session.observe().state.session_revision
    second = session._prepare_save(operation_id="save-a")
    assert first.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert second.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert session.observe().state.session_revision == first_revision


def test_close_terminal_observation_and_old_facade_are_stable_and_stale() -> None:
    _, session = stage_session()
    facade = session.editing
    before = facade.observe()
    prepared = session._prepare_close(operation_id="close-a")
    assert isinstance(prepared, session_module._PreparedClose)
    session._begin_close(prepared)
    terminal = session._commit_close(operation_id="close-a")
    observation = terminal.observation
    assert observation.state.status is session_module.ProjectSessionStatus.CLOSED
    assert observation.project is None
    assert observation.semantic_snapshot is None
    assert facade.observe() is observation.editing
    assert facade.observe() == before

    rejected = facade.execute(
        ProjectEditRequest(
            expected=before.version,
            operations=(ReplaceProgramSettingsEdit(settings(width=640)),),
            name="Late edit",
        )
    )
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.SESSION_STALE
    assert rejected.observation is observation.editing
    for replay in (
        facade.undo(expected=before.version),
        facade.redo(expected=before.version),
    ):
        assert replay.status is ProjectEditStatus.REJECTED
        assert replay.error is not None
        assert replay.error.code is ProjectEditingErrorCode.SESSION_STALE
        assert replay.observation is observation.editing


def test_close_cancel_returns_ready_without_terminalizing_facade() -> None:
    _, session = stage_session()
    facade = session.editing
    before = session.observe()
    prepared = session._prepare_close(operation_id="close-cancel")
    assert isinstance(prepared, session_module._PreparedClose)
    cancelled = session._cancel_close(prepared)
    after = session.observe()
    assert cancelled.status is session_module.ProjectSessionOperationStatus.CANCELLED
    assert after.state.status is session_module.ProjectSessionStatus.READY
    assert after.state.project_revision == before.state.project_revision
    assert after.state.session_revision == before.state.session_revision + 2
    assert session.editing is facade
    assert facade.observe() == after.editing


@pytest.mark.parametrize(
    ("transition_name", "expected_status", "expected_result"),
    (
        (
            "_cancel_close_state",
            session_module.ProjectSessionStatus.READY,
            session_module.ProjectSessionOperationStatus.CANCELLED,
        ),
        (
            "_begin_close_state",
            session_module.ProjectSessionStatus.CLOSING,
            session_module.ProjectSessionOperationStatus.COMMITTED,
        ),
    ),
)
def test_close_state_completion_does_not_clone_or_snapshot_under_owner_lock(
    monkeypatch: pytest.MonkeyPatch,
    transition_name: str,
    expected_status: session_module.ProjectSessionStatus,
    expected_result: session_module.ProjectSessionOperationStatus,
) -> None:
    _, session = stage_session(suffix=transition_name)
    before = session.observe()
    prepared = session._prepare_close(operation_id=f"close-{transition_name}")
    assert isinstance(prepared, session_module._PreparedClose)
    preparing = session._published
    clone = session_module.clone_target_project
    snapshot = session_module.create_project_semantic_snapshot

    def unexpected_materialization(*args, **kwargs):
        raise AssertionError("Close state completion must not materialize a result")

    monkeypatch.setattr(session_module, "clone_target_project", unexpected_materialization)
    monkeypatch.setattr(
        session_module,
        "create_project_semantic_snapshot",
        unexpected_materialization,
    )
    completion = getattr(session, transition_name)(prepared)

    assert isinstance(completion, session_module._CompletedCloseState)
    assert completion.status is expected_result
    assert completion.state is session._published
    assert completion.state is not preparing
    assert completion.state.status is expected_status
    assert completion.state.project_revision == before.state.project_revision
    assert completion.state.session_revision == before.state.session_revision + 2

    monkeypatch.setattr(session_module, "clone_target_project", clone)
    monkeypatch.setattr(session_module, "create_project_semantic_snapshot", snapshot)
    resolved = session._resolve_close_completion(completion)
    assert resolved.status is expected_result
    assert resolved.operation_id == prepared.operation_id
    assert resolved.session_id == session.session_id
    assert resolved.observation.state.status is expected_status
    assert resolved.observation.project is not before.project
    assert resolved.observation.project.id == before.project.id
    assert resolved.observation.semantic_snapshot == before.semantic_snapshot
    assert resolved.observation.editing == before.editing


def test_close_terminal_state_completion_defers_public_result_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, session = stage_session(suffix="terminal-state")
    prepared = session._prepare_close(operation_id="close-terminal-state")
    assert isinstance(prepared, session_module._PreparedClose)
    accepted = session._begin_close_state(prepared)
    assert isinstance(accepted, session_module._CompletedCloseState)
    result_type = session_module.ProjectSessionOperationResult

    def unexpected_result(*args, **kwargs):
        raise AssertionError("terminal state completion must not construct public result")

    monkeypatch.setattr(session_module, "ProjectSessionOperationResult", unexpected_result)
    completion = session._commit_close_state(operation_id=prepared.operation_id)

    assert isinstance(completion, session_module._CompletedCloseState)
    assert completion.state is None
    assert completion.terminal_observation is session.observe()
    assert completion.terminal_observation.state.status is (
        session_module.ProjectSessionStatus.CLOSED
    )
    assert completion.terminal_observation.state.session_revision == (
        accepted.state.session_revision + 1
    )

    monkeypatch.setattr(session_module, "ProjectSessionOperationResult", result_type)
    resolved = session._resolve_close_completion(completion)
    assert isinstance(resolved, result_type)
    assert resolved.status is session_module.ProjectSessionOperationStatus.COMMITTED
    assert resolved.observation is completion.terminal_observation


def test_close_state_rejection_is_typed_and_preserves_exact_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, owner = stage_session(suffix="state-owner")
    _, foreign = stage_session(suffix="state-foreign")
    active = owner._prepare_close(operation_id="close-state-owner")
    other = foreign._prepare_close(operation_id="close-state-foreign")
    assert isinstance(active, session_module._PreparedClose)
    assert isinstance(other, session_module._PreparedClose)
    exact_owner = owner._published
    clone = session_module.clone_target_project
    snapshot = session_module.create_project_semantic_snapshot

    def unexpected_materialization(*args, **kwargs):
        raise AssertionError("typed Close rejection must not materialize under lock")

    monkeypatch.setattr(session_module, "clone_target_project", unexpected_materialization)
    monkeypatch.setattr(
        session_module,
        "create_project_semantic_snapshot",
        unexpected_materialization,
    )
    foreign_completion = owner._begin_close_state(other)
    replay_preparation = owner._prepare_close_state(operation_id="close-replay")

    assert isinstance(foreign_completion, session_module._CloseStateRejection)
    assert isinstance(replay_preparation, session_module._CloseStateRejection)
    assert owner._published is exact_owner

    monkeypatch.setattr(session_module, "clone_target_project", clone)
    monkeypatch.setattr(session_module, "create_project_semantic_snapshot", snapshot)
    foreign_result = owner._resolve_close_completion(foreign_completion)
    replay_result = owner._resolve_close_preparation(replay_preparation)
    assert foreign_result.error.code is session_module.ProjectSessionErrorCode.OPERATION_STALE
    assert replay_result.error.code is session_module.ProjectSessionErrorCode.OPERATION_ACTIVE
    assert owner._published is exact_owner

    accepted = owner._begin_close_state(active)
    assert isinstance(accepted, session_module._CompletedCloseState)
    stale_replay = owner._cancel_close_state(active)
    assert isinstance(stale_replay, session_module._CloseStateRejection)
    assert owner._published is accepted.state
    foreign._cancel_close(other)


def test_close_save_prepare_and_success_never_publish_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, session = stage_session(suffix="close-save-success")
    edit_settings(session, width=1_280)
    dirty = session.observe()
    close = session._prepare_close(operation_id="close-save-success")
    assert isinstance(close, session_module._PreparedClose)
    close_preparing = session.observe()

    prepared = session._prepare_close_save(close)
    saving = session.observe()

    assert isinstance(prepared, session_module._PreparedCloseSave)
    assert saving.state.status is session_module.ProjectSessionStatus.SAVING
    assert saving.state.operation_id == close.operation_id
    assert saving.state.session_revision == close_preparing.state.session_revision + 1
    assert saving.state.project_revision == dirty.state.project_revision
    assert saving.state.is_dirty
    assert saving.state.path == dirty.state.path
    assert saving.state.source_kind is dirty.state.source_kind
    assert saving.editing.history == dirty.editing.history
    assert prepared.operation_id == close.operation_id
    assert prepared.session_id == session.session_id
    assert prepared.project_revision == saving.state.project_revision
    assert prepared.semantic_snapshot == saving.semantic_snapshot
    assert prepared.history is session._published.history
    assert prepared.history.cursor == saving.editing.history.cursor
    assert prepared.saved_baseline is session._published.saved_baseline
    assert prepared.saved_baseline != prepared.semantic_snapshot
    assert prepared.path == saving.state.path
    assert prepared.source_kind is session_module.DocumentSourceKind.CANONICAL

    version = saving.editing.version
    blocked = (
        session.editing.execute(
            ProjectEditRequest(
                expected=version,
                operations=(ReplaceProgramSettingsEdit(settings(width=960)),),
                name="Blocked Close Save edit",
            )
        ),
        session.editing.undo(expected=version),
        session.editing.redo(expected=version),
    )
    for result in blocked:
        assert result.status is ProjectEditStatus.REJECTED
        assert result.error is not None
        assert result.error.code is ProjectEditingErrorCode.SESSION_NOT_EDITABLE

    def unexpected_complete_save(*args, **kwargs):
        raise AssertionError("Close Save must not use ordinary _complete_save")

    monkeypatch.setattr(type(session), "_complete_save", unexpected_complete_save)
    committed = session._complete_close_save(prepared, succeeded=True)
    closing = session.observe()

    assert committed.status is session_module.ProjectSessionOperationStatus.COMMITTED
    assert closing.state.status is session_module.ProjectSessionStatus.CLOSING
    assert closing.state.operation_id == close.operation_id
    assert closing.state.session_revision == saving.state.session_revision + 1
    assert closing.state.project_revision == dirty.state.project_revision
    assert not closing.state.is_dirty
    assert closing.state.path == dirty.state.path
    assert closing.state.source_kind is dirty.state.source_kind
    assert closing.semantic_snapshot == saving.semantic_snapshot
    assert closing.editing.history == dirty.editing.history


def test_close_save_acceptance_state_defers_project_materialization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, session = stage_session(suffix="close-save-state")
    edit_settings(session, width=1_279)
    close = session._prepare_close(operation_id="close-save-state")
    assert isinstance(close, session_module._PreparedClose)
    prepared = session._prepare_close_save(close)
    assert isinstance(prepared, session_module._PreparedCloseSave)
    clone = session_module.clone_target_project
    snapshot = session_module.create_project_semantic_snapshot

    def unexpected_materialization(*args, **kwargs):
        raise AssertionError("Close Save state completion must remain project-free")

    monkeypatch.setattr(session_module, "clone_target_project", unexpected_materialization)
    monkeypatch.setattr(
        session_module,
        "create_project_semantic_snapshot",
        unexpected_materialization,
    )
    completion = session._complete_close_save_state(prepared, succeeded=True)

    assert isinstance(completion, session_module._CompletedCloseState)
    assert completion.state is session._published
    assert completion.state.status is session_module.ProjectSessionStatus.CLOSING
    assert not completion.state.dirty

    monkeypatch.setattr(session_module, "clone_target_project", clone)
    monkeypatch.setattr(session_module, "create_project_semantic_snapshot", snapshot)
    resolved = session._resolve_close_completion(completion)
    assert resolved.status is session_module.ProjectSessionOperationStatus.COMMITTED
    assert resolved.observation.state.status is session_module.ProjectSessionStatus.CLOSING
    assert resolved.observation.semantic_snapshot == prepared.semantic_snapshot


@pytest.mark.parametrize("error_kind", ("session", "storage"))
def test_close_save_typed_error_restores_dirty_ready_and_editing(
    error_kind: str,
) -> None:
    _, session = stage_session(suffix=f"close-save-{error_kind}")
    edit_settings(session, width=1_280)
    dirty = session.observe()
    close = session._prepare_close(operation_id=f"close-save-{error_kind}")
    assert isinstance(close, session_module._PreparedClose)
    prepared = session._prepare_close_save(close)
    assert isinstance(prepared, session_module._PreparedCloseSave)
    saving = session.observe()
    if error_kind == "session":
        error = session_module.ProjectSessionError(
            session_module.ProjectSessionErrorCode.PUBLICATION_PLAN_MISMATCH,
            "Close Save failed before publication",
            "close_save_publication",
            close.operation_id,
            saving.state.path,
        )
    else:
        error = ProjectStorageError(
            ProjectStorageErrorCode.WRITE_FAILED,
            "Close Save storage write failed",
            ProjectStoragePhase.WRITE,
            close.operation_id,
            saving.state.path,
        )

    rejected = session._complete_close_save(prepared, error=error)
    ready = session.observe()

    assert rejected.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert rejected.error is error
    assert ready.state.status is session_module.ProjectSessionStatus.READY
    assert ready.state.operation_id is None
    assert ready.state.last_error is error
    assert ready.state.is_dirty
    assert ready.state.session_revision == saving.state.session_revision + 1
    assert ready.state.project_revision == dirty.state.project_revision
    assert ready.state.path == dirty.state.path
    assert ready.state.source_kind is dirty.state.source_kind
    assert ready.semantic_snapshot == dirty.semantic_snapshot
    assert ready.editing.history == dirty.editing.history

    edited = session.editing.execute(
        ProjectEditRequest(
            expected=ready.editing.version,
            operations=(ReplaceProgramSettingsEdit(settings(width=960)),),
            name="Edit after failed Close Save",
        )
    )
    assert edited.status is ProjectEditStatus.COMMITTED


def test_close_save_cancel_restores_dirty_ready_without_baseline_change() -> None:
    _, session = stage_session(suffix="close-save-cancel")
    edit_settings(session, width=1_280)
    dirty = session.observe()
    close = session._prepare_close(operation_id="close-save-cancel")
    assert isinstance(close, session_module._PreparedClose)
    prepared = session._prepare_close_save(close)
    assert isinstance(prepared, session_module._PreparedCloseSave)
    saving = session.observe()

    cancelled = session._complete_close_save(prepared, cancelled=True)
    ready = session.observe()

    assert cancelled.status is session_module.ProjectSessionOperationStatus.CANCELLED
    assert ready.state.status is session_module.ProjectSessionStatus.READY
    assert ready.state.operation_id is None
    assert ready.state.last_error is None
    assert ready.state.is_dirty
    assert ready.state.session_revision == saving.state.session_revision + 1
    assert ready.state.project_revision == dirty.state.project_revision
    assert ready.semantic_snapshot == dirty.semantic_snapshot
    assert ready.editing.history == dirty.editing.history
    edited = session.editing.execute(
        ProjectEditRequest(
            expected=ready.editing.version,
            operations=(ReplaceProgramSettingsEdit(settings(width=960)),),
            name="Edit after cancelled Close Save",
        )
    )
    assert edited.status is ProjectEditStatus.COMMITTED


@pytest.mark.parametrize(
    "source_kind",
    (
        session_module.DocumentSourceKind.RECOVERED,
    ),
)
def test_close_save_noncanonical_requires_save_as_and_preserves_close(
    source_kind: session_module.DocumentSourceKind,
) -> None:
    _, session = stage_session(
        suffix=f"close-save-{source_kind.value}",
        source_kind=source_kind,
    )
    edit_settings(session, width=1_280)
    close = session._prepare_close(
        operation_id=f"close-save-{source_kind.value}"
    )
    assert isinstance(close, session_module._PreparedClose)
    close_preparing = session.observe()

    rejected = session._prepare_close_save(close)
    after_rejection = session.observe()

    assert rejected.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert rejected.error is not None
    assert (
        rejected.error.code
        is session_module.ProjectSessionErrorCode.SAVE_AS_REQUIRED
    )
    assert after_rejection.state == close_preparing.state
    assert after_rejection.semantic_snapshot == close_preparing.semantic_snapshot
    assert after_rejection.editing == close_preparing.editing
    cancelled = session._cancel_close(close)
    assert cancelled.status is session_module.ProjectSessionOperationStatus.CANCELLED
    assert session.observe().state.status is session_module.ProjectSessionStatus.READY


def test_close_save_foreign_stale_and_replay_do_not_change_owner() -> None:
    _, owner = stage_session(suffix="close-save-owner")
    _, other = stage_session(suffix="close-save-other")
    edit_settings(owner, width=1_280)
    edit_settings(other, width=960)
    owner_close = owner._prepare_close(operation_id="close-save-owner")
    other_close = other._prepare_close(operation_id="close-save-other")
    assert isinstance(owner_close, session_module._PreparedClose)
    assert isinstance(other_close, session_module._PreparedClose)
    owner_before_foreign = owner.observe()

    foreign_prepare = owner._prepare_close_save(other_close)
    assert foreign_prepare.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert foreign_prepare.error is not None
    assert (
        foreign_prepare.error.code
        is session_module.ProjectSessionErrorCode.OPERATION_STALE
    )
    assert owner.observe().state == owner_before_foreign.state

    owner_save = owner._prepare_close_save(owner_close)
    other_save = other._prepare_close_save(other_close)
    assert isinstance(owner_save, session_module._PreparedCloseSave)
    assert isinstance(other_save, session_module._PreparedCloseSave)
    owner_before_completion = owner.observe()
    foreign_complete = owner._complete_close_save(other_save, cancelled=True)
    assert foreign_complete.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert foreign_complete.error is not None
    assert (
        foreign_complete.error.code
        is session_module.ProjectSessionErrorCode.OPERATION_STALE
    )
    assert owner.observe().state == owner_before_completion.state

    owner._complete_close_save(owner_save, succeeded=True)
    after_success = owner.observe()
    with pytest.raises(RuntimeError, match="published Close Save"):
        owner._complete_close_save(owner_save, succeeded=True)
    stale_replay = owner._complete_close_save(owner_save, cancelled=True)
    assert stale_replay.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert stale_replay.error is not None
    assert stale_replay.error.code is session_module.ProjectSessionErrorCode.OPERATION_STALE
    assert owner.observe().state == after_success.state
    other._complete_close_save(other_save, cancelled=True)

    _, stale_owner = stage_session(suffix="close-save-stale")
    edit_settings(stale_owner, width=1_280)
    stale_close = stale_owner._prepare_close(operation_id="close-save-stale")
    assert isinstance(stale_close, session_module._PreparedClose)
    stale_owner._cancel_close(stale_close)
    ready = stale_owner.observe()
    stale_prepare = stale_owner._prepare_close_save(stale_close)
    assert stale_prepare.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert stale_prepare.error is not None
    assert stale_prepare.error.code is session_module.ProjectSessionErrorCode.OPERATION_STALE
    assert stale_owner.observe().state == ready.state


def test_close_save_prepare_final_guard_rejects_state_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, session = stage_session(suffix="close-save-race")
    edit_settings(session, width=1_280)
    close = session._prepare_close(operation_id="close-save-race")
    assert isinstance(close, session_module._PreparedClose)
    close_preparing = session.observe()
    original_clone = session_module.clone_target_project
    triggered = False

    def clone_while_close_changes(project):
        nonlocal triggered
        cloned = original_clone(project)
        if not triggered:
            triggered = True
            cancelled = session._cancel_close(close)
            assert (
                cancelled.status
                is session_module.ProjectSessionOperationStatus.CANCELLED
            )
        return cloned

    monkeypatch.setattr(session_module, "clone_target_project", clone_while_close_changes)
    rejected = session._prepare_close_save(close)
    ready = session.observe()

    assert triggered
    assert rejected.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is session_module.ProjectSessionErrorCode.OPERATION_STALE
    assert ready.state.status is session_module.ProjectSessionStatus.READY
    assert ready.state.operation_id is None
    assert ready.state.is_dirty
    assert ready.state.session_revision == close_preparing.state.session_revision + 1
    assert ready.state.project_revision == close_preparing.state.project_revision
    assert ready.semantic_snapshot == close_preparing.semantic_snapshot
    assert ready.editing.history == close_preparing.editing.history


def test_second_close_is_operation_active_without_disrupting_first_close() -> None:
    _, session = stage_session()
    first = session._prepare_close(operation_id="close-first")
    assert isinstance(first, session_module._PreparedClose)
    active_before = session.observe()

    second = session._prepare_close(operation_id="close-second")
    active_after = session.observe()
    assert second.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert second.operation_id == "close-second"
    assert second.error is not None
    assert second.error.code is session_module.ProjectSessionErrorCode.OPERATION_ACTIVE
    assert second.error.operation_id == "close-second"
    assert second.observation.state == active_before.state
    assert active_after.state == active_before.state
    assert active_after.semantic_snapshot == active_before.semantic_snapshot
    assert active_after.editing == active_before.editing
    competing_save = session._prepare_save(operation_id="save-during-close")
    assert competing_save.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert competing_save.error is not None
    assert competing_save.error.code is session_module.ProjectSessionErrorCode.OPERATION_ACTIVE
    assert competing_save.error.operation_id == "save-during-close"
    assert session.observe().state == active_before.state

    begun = session._begin_close(first)
    assert begun.status is session_module.ProjectSessionOperationStatus.COMMITTED
    completed = session._commit_close(operation_id="close-first")
    assert completed.status is session_module.ProjectSessionOperationStatus.COMMITTED
    assert completed.observation.state.status is session_module.ProjectSessionStatus.CLOSED


def test_cross_session_stale_operations_do_not_disrupt_active_save_or_close() -> None:
    _, save_owner = stage_session(suffix="save-owner")
    _, other_save = stage_session(suffix="other-save")
    edit_settings(save_owner, width=1_280)
    edit_settings(other_save, width=960)
    foreign_save = other_save._prepare_save(operation_id="foreign-save")
    active_save = save_owner._prepare_save(operation_id="active-save")
    assert isinstance(foreign_save, session_module._PreparedSave)
    assert isinstance(active_save, session_module._PreparedSave)
    save_before = save_owner.observe()

    stale_save = save_owner._complete_save(foreign_save, cancelled=True)
    assert stale_save.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert stale_save.error is not None
    assert stale_save.error.code is session_module.ProjectSessionErrorCode.OPERATION_STALE
    assert stale_save.error.operation_id == foreign_save.operation_id
    assert save_owner.observe().state == save_before.state
    assert save_owner._complete_save(
        active_save,
        succeeded=True,
    ).status is session_module.ProjectSessionOperationStatus.COMMITTED
    other_save._complete_save(foreign_save, cancelled=True)

    _, close_owner = stage_session(suffix="close-owner")
    _, other_close = stage_session(suffix="other-close")
    foreign_close = other_close._prepare_close(operation_id="foreign-close")
    active_close = close_owner._prepare_close(operation_id="active-close")
    assert isinstance(foreign_close, session_module._PreparedClose)
    assert isinstance(active_close, session_module._PreparedClose)
    close_before = close_owner.observe()

    stale_close = close_owner._begin_close(foreign_close)
    assert stale_close.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert stale_close.error is not None
    assert stale_close.error.code is session_module.ProjectSessionErrorCode.OPERATION_STALE
    assert stale_close.error.operation_id == foreign_close.operation_id
    assert close_owner.observe().state == close_before.state
    close_owner._begin_close(active_close)
    assert close_owner._commit_close(
        operation_id="active-close"
    ).status is session_module.ProjectSessionOperationStatus.COMMITTED
    other_close._cancel_close(foreign_close)


def test_staged_discard_is_terminal_and_idempotent() -> None:
    project = make_project()
    snapshot = create_project_semantic_snapshot(project)
    staged = session_module._stage_project_session(
        session_module._StageProjectSessionRequest(
            "stage-discard",
            "session-discard",
            project,
            snapshot,
            session_module.DocumentSourceKind.CANONICAL,
            "movix.project.v0.4",
            Path("E:/projects/discard.movix"),
            snapshot,
        )
    )
    facade = staged.session.editing
    staged.discard(operation_id="stage-discard")
    staged.discard(operation_id="stage-discard")
    with pytest.raises(RuntimeError):
        _ = staged.session
    assert facade.observe().version.session_id == "session-discard"
    with pytest.raises(RuntimeError):
        staged._consume_for_workspace_commit(operation_id="stage-discard")


def test_two_sessions_are_fully_isolated_and_never_redirect_correlation() -> None:
    _, first = stage_session(suffix="a")
    _, second = stage_session(suffix="b")
    second_before = second.observe()
    assert first.editing is not second.editing

    edit_settings(first, width=1_280)
    prepared_save = first._prepare_save(operation_id="save-a")
    assert isinstance(prepared_save, session_module._PreparedSave)
    first._complete_save(prepared_save, succeeded=True)
    prepared_close = first._prepare_close(operation_id="close-a")
    assert isinstance(prepared_close, session_module._PreparedClose)
    first._begin_close(prepared_close)
    first._commit_close(operation_id="close-a")
    second_after_first_closed = second.observe()
    assert second_after_first_closed.state == second_before.state
    assert second_after_first_closed.semantic_snapshot == second_before.semantic_snapshot
    assert second_after_first_closed.editing == second_before.editing

    cross = second.editing.execute(
        ProjectEditRequest(
            expected=first.editing.observe().version,
            operations=(ReplaceProgramSettingsEdit(settings(width=800)),),
            name="Cross-session edit",
        )
    )
    assert cross.status is ProjectEditStatus.REJECTED
    assert cross.error is not None
    assert cross.error.code is ProjectEditingErrorCode.SESSION_STALE
    second_after_cross = second.observe()
    assert second_after_cross.state == second_before.state
    assert second_after_cross.semantic_snapshot == second_before.semantic_snapshot
    assert second_after_cross.editing == second_before.editing


def test_private_owner_contains_no_legacy_document_or_timeline_session() -> None:
    _, session = stage_session()
    source = inspect.getsource(session_module)
    assert "LegacyV02SequenceProgramCandidate" not in source
    assert "DocumentSession(" not in source
    assert "TimelineEditSession(" not in source
    assert "workspace_commands" not in source
    assert not hasattr(session, "__dict__")


def test_snapshot_algorithm_and_public_surface_are_single_after_cutover() -> None:
    root = Path(__file__).parents[2]
    editing_source = (root / "src/movix/editing").glob("*.py")
    text = "\n".join(path.read_text(encoding="utf-8") for path in editing_source)
    assert "def project_semantic_snapshot" not in text
    assert "class ProjectSemanticSnapshot" not in text
    assert not (root / "src/movix/editing/_project_semantics.py").exists()
    assert len(core.__all__) == len(set(core.__all__)) == 58
    assert len(editing.__all__) == len(set(editing.__all__)) == 32
    assert len(app.__all__) == len(set(app.__all__)) == 167
    for name in (
        "ProjectSession",
        "ProjectSessionState",
        "ProjectSessionObservation",
        "ProjectSessionOperationResult",
    ):
        assert name in app.__all__
        assert hasattr(app, name)
    assert core.PROJECT_JSON_SCHEMA == "movix.project.v0.4"
