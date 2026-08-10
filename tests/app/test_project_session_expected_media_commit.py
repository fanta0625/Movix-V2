from __future__ import annotations

from dataclasses import FrozenInstanceError, fields, is_dataclass
from pathlib import Path

import pytest

import movix.app.project_session as session_module
from movix.core._project_semantic_snapshot import create_project_semantic_snapshot
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor
from movix.editing._project_history import (
    AssetAbsentState,
    AssetChange,
    AssetPresentState,
    PreparedProjectCommit,
    ProjectChangeSet,
    ProjectMutationOrigin,
    ProjectMutationTransaction,
)
from movix.editing.project_result import (
    ProjectEditingErrorCode,
    ProjectEditStatus,
)
from movix.editing.project_edits import ProjectEditRequest, ReplaceProgramSettingsEdit

from tests.app.test_project_session_foundation import make_project, settings, stage_session
from tests.editing.test_expected_media_asset_change import baseline, make_asset


def asset_transaction(
    session,
    change: AssetChange,
    *,
    revision: int | None = None,
    transaction_id: str = "asset-transaction",
) -> ProjectMutationTransaction:
    return ProjectMutationTransaction(
        session_id=session.session_id,
        project_id=session.project_id,
        sequence_id=session.sequence_id,
        graph_id=None,
        expected_project_revision=(
            session.observe().state.project_revision
            if revision is None
            else revision
        ),
        transaction_id=transaction_id,
        name="Expected media asset change",
        impact_summary=("asset",),
        origin=ProjectMutationOrigin.MANUAL,
        changes=ProjectChangeSet((change,)),
    )


def project_with_asset(asset):
    project = make_project()
    project.add_asset(
        asset_id=asset.id,
        name=asset.name,
        semantic_media_target=asset.semantic_media_target,
        expected_media_baseline=asset.expected_media_baseline,
        streams=asset.streams,
        metadata=asset.metadata,
    )
    return project


def absent_to_present(session, asset, *, transaction_id: str):
    return asset_transaction(
        session,
        AssetChange(
            AssetAbsentState(asset.id),
            AssetPresentState(asset),
        ),
        transaction_id=transaction_id,
    )


def test_asset_import_publishes_project_history_snapshot_dirty_and_revisions_once() -> None:
    _, session = stage_session(suffix="asset-import")
    before = session.observe()
    before_state_id = session._published.state_id
    imported = make_asset()

    result = session._execute_asset_transaction(
        absent_to_present(session, imported, transaction_id="asset-import")
    )

    after = session.observe()
    assert result.status is ProjectEditStatus.COMMITTED
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.state.session_revision == before.state.session_revision + 1
    assert after.state.is_dirty
    assert after.editing.history.cursor == 1
    assert after.editing.history.entry_count == 1
    assert after.project is not None
    assert after.project.get_asset(imported.id) == imported
    assert session._published.state_id != before_state_id


def test_asset_accept_relink_and_replace_keep_the_declared_complete_before_after() -> None:
    current = make_asset()
    _, session = stage_session(
        suffix="asset-shapes",
        project=project_with_asset(current),
    )

    accepted = make_asset(expected_media_baseline=baseline())
    accepted_result = session._execute_asset_transaction(
        asset_transaction(
            session,
            AssetChange(AssetPresentState(current), AssetPresentState(accepted)),
            transaction_id="asset-accept",
        )
    )
    assert accepted_result.status is ProjectEditStatus.COMMITTED
    accepted_current = session.observe().project.get_asset("asset-1")
    assert accepted_current.semantic_media_target == current.semantic_media_target
    assert accepted_current.expected_media_baseline == accepted.expected_media_baseline
    assert accepted_current.streams == current.streams
    assert accepted_current.metadata == current.metadata

    relinked = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/relinked.mov",
        ),
        expected_media_baseline=accepted.expected_media_baseline,
    )
    relink_result = session._execute_asset_transaction(
        asset_transaction(
            session,
            AssetChange(
                AssetPresentState(accepted),
                AssetPresentState(relinked),
            ),
            transaction_id="asset-relink",
        )
    )
    assert relink_result.status is ProjectEditStatus.COMMITTED
    relinked_current = session.observe().project.get_asset("asset-1")
    assert relinked_current.semantic_media_target == relinked.semantic_media_target
    assert relinked_current.expected_media_baseline == accepted.expected_media_baseline

    replacement = make_asset(
        name="Replacement",
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/replacement.mov",
        ),
        expected_media_baseline=accepted.expected_media_baseline,
    )
    replace_result = session._execute_asset_transaction(
        asset_transaction(
            session,
            AssetChange(
                AssetPresentState(relinked),
                AssetPresentState(replacement),
            ),
            transaction_id="asset-replace",
        )
    )
    assert replace_result.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.get_asset("asset-1") == replacement
    assert session.observe().editing.history.cursor == 3


def test_asset_undo_redo_restore_exact_target_and_baseline_without_external_observation() -> None:
    current = make_asset()
    replacement = make_asset(name="Replacement")
    _, session = stage_session(
        suffix="asset-undo-redo",
        project=project_with_asset(current),
    )
    committed = session._execute_asset_transaction(
        asset_transaction(
            session,
            AssetChange(AssetPresentState(current), AssetPresentState(replacement)),
            transaction_id="asset-replace",
        )
    )
    assert committed.status is ProjectEditStatus.COMMITTED
    expected = session.observe().editing.version

    undone = session.editing.undo(expected=expected)
    assert undone.status is ProjectEditStatus.COMMITTED
    after_undo = session.observe()
    assert after_undo.project.get_asset("asset-1") == current
    assert after_undo.editing.history.cursor == 0

    redone = session.editing.redo(expected=after_undo.editing.version)
    assert redone.status is ProjectEditStatus.COMMITTED
    after_redo = session.observe()
    assert after_redo.project.get_asset("asset-1") == replacement
    assert after_redo.editing.history.cursor == 1


def test_asset_no_op_preserves_state_identity_history_and_redo_branch() -> None:
    current = make_asset()
    replacement = make_asset(name="Replacement")
    _, session = stage_session(
        suffix="asset-no-op",
        project=project_with_asset(current),
    )
    session._execute_asset_transaction(
        asset_transaction(
            session,
            AssetChange(AssetPresentState(current), AssetPresentState(replacement)),
            transaction_id="asset-edit",
        )
    )
    undone = session.editing.undo(expected=session.observe().editing.version)
    assert undone.status is ProjectEditStatus.COMMITTED
    before = session.observe()
    before_state_id = session._published.state_id
    before_snapshot = create_project_semantic_snapshot(session._published.project)
    no_op = session._execute_asset_transaction(
        asset_transaction(
            session,
            AssetChange(AssetPresentState(current), AssetPresentState(current)),
            transaction_id="asset-no-op",
        )
    )
    after = session.observe()
    assert no_op.status is ProjectEditStatus.NO_OP
    assert session._published.state_id == before_state_id
    assert after.state == before.state
    assert after.editing == before.editing
    assert create_project_semantic_snapshot(session._published.project) == before_snapshot
    assert after.editing.history.can_redo


@pytest.mark.parametrize("operation", ("save", "save_as"))
def test_prepared_asset_is_stale_after_save_state_replacement(operation: str) -> None:
    current = make_asset()
    replacement = make_asset(name="Replacement")
    _, session = stage_session(
        suffix=f"asset-stale-{operation}",
        project=project_with_asset(current),
    )
    prepared = session._prepare_asset_transaction(
        asset_transaction(
            session,
            AssetChange(AssetPresentState(current), AssetPresentState(replacement)),
            transaction_id=f"asset-stale-{operation}",
        )
    )
    assert isinstance(prepared, PreparedProjectCommit)

    if operation == "save":
        # Make the Save path meaningful while retaining the prepared Asset base.
        edit_result = session.execute_editing(
            ProjectEditRequest(
                expected=session.editing.observe().version,
                operations=(ReplaceProgramSettingsEdit(settings(width=1_280)),),
                name="Dirty before Save",
            )
        )
        assert edit_result.status is ProjectEditStatus.COMMITTED
        # The prepared Asset deliberately targets the state before this edit.
        prepared = session._prepare_asset_transaction(
            asset_transaction(
                session,
                AssetChange(
                    AssetPresentState(current),
                    AssetPresentState(replacement),
                ),
                transaction_id="asset-stale-after-edit",
            )
        )
        assert isinstance(prepared, PreparedProjectCommit)
        saving = session._prepare_save(operation_id="save-after-asset-prepare")
        assert isinstance(saving, session_module._PreparedSave)
        session._complete_save(saving, succeeded=True)
    else:
        saving = session._prepare_save_as(
            operation_id="save-as-after-asset-prepare",
            target=Path("E:/projects/asset-stale-save-as.movix"),
        )
        assert isinstance(saving, session_module._PreparedSave)
        session._commit_save_as(saving)

    before_rejection = session.observe()
    stale = session._commit_edit(prepared)
    after_rejection = session.observe()
    assert stale.status is ProjectEditStatus.REJECTED
    assert stale.error is not None
    assert stale.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert after_rejection.state == before_rejection.state
    assert after_rejection.semantic_snapshot == before_rejection.semantic_snapshot
    assert after_rejection.editing == before_rejection.editing


def test_asset_prepare_and_commit_reject_foreign_conflicting_and_tampered_inputs_without_partial_publish() -> None:
    current = make_asset()
    replacement = make_asset(name="Replacement")
    _, owner = stage_session(
        suffix="asset-rejection-owner",
        project=project_with_asset(current),
    )
    _, other = stage_session(suffix="asset-rejection-other")
    before = owner.observe()

    foreign = asset_transaction(
        other,
        AssetChange(AssetAbsentState("asset-1"), AssetPresentState(replacement)),
        transaction_id="foreign-transaction",
    )
    foreign_result = owner._execute_asset_transaction(foreign)
    assert foreign_result.status is ProjectEditStatus.REJECTED
    assert foreign_result.error is not None
    assert foreign_result.error.code is ProjectEditingErrorCode.SESSION_STALE
    assert owner.observe().state == before.state

    conflict = owner._execute_asset_transaction(
        asset_transaction(
            owner,
            AssetChange(
                AssetPresentState(make_asset(name="Wrong before")),
                AssetPresentState(replacement),
            ),
            transaction_id="conflicting-before",
        )
    )
    assert conflict.status is ProjectEditStatus.REJECTED
    assert conflict.error is not None
    assert conflict.error.code is ProjectEditingErrorCode.MUTATION_CONFLICT
    assert owner.observe().state == before.state

    prepared = owner._prepare_asset_transaction(
        asset_transaction(
            owner,
            AssetChange(AssetPresentState(current), AssetPresentState(replacement)),
            transaction_id="tampered-candidate",
        )
    )
    assert isinstance(prepared, PreparedProjectCommit)
    prepared.next_candidate.get_asset("asset-1")._metadata["tampered"] = True
    tampered = owner._commit_edit(prepared)
    assert tampered.status is ProjectEditStatus.REJECTED
    assert tampered.error is not None
    assert tampered.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    after = owner.observe()
    assert after.state == before.state
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing == before.editing


def test_clone_failure_during_asset_commit_keeps_prepared_state_retryable(monkeypatch) -> None:
    current = make_asset()
    replacement = make_asset(name="Replacement")
    _, session = stage_session(
        suffix="asset-clone-failure",
        project=project_with_asset(current),
    )
    prepared = session._prepare_asset_transaction(
        asset_transaction(
            session,
            AssetChange(AssetPresentState(current), AssetPresentState(replacement)),
            transaction_id="clone-failure",
        )
    )
    assert isinstance(prepared, PreparedProjectCommit)
    before = session.observe()
    original_clone = session_module.clone_target_project

    def fail_once(_project):
        monkeypatch.setattr(session_module, "clone_target_project", original_clone)
        raise ValueError("clone failed")

    monkeypatch.setattr(session_module, "clone_target_project", fail_once)
    failed = session._commit_edit(prepared)
    assert failed.status is ProjectEditStatus.REJECTED
    assert failed.error is not None
    assert failed.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert session.observe().state == before.state
    assert prepared.prepare_id in session._prepared_edits

    committed = session._commit_edit(prepared)
    assert committed.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.get_asset("asset-1") == replacement


def test_source_context_is_frozen_private_and_stable_across_non_source_changes() -> None:
    _, session = stage_session(suffix="source-context-stable")
    first = session._observe_source_context()
    second = session._observe_source_context()
    assert is_dataclass(first)
    assert tuple(field.name for field in fields(first)) == (
        "session_id",
        "source_context_id",
        "source_context_revision",
        "path",
        "source_kind",
        "source_schema",
        "document_context",
    )
    assert first == second
    assert first.session_id == session.session_id
    assert first.source_context_revision == 0
    assert first.document_context.document_path == "E:/projects/source-context-stable.movix"
    with pytest.raises(FrozenInstanceError):
        first.source_context_revision = 1

    before_id = first.source_context_id
    session.execute_editing(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(ReplaceProgramSettingsEdit(settings(width=1_280)),),
            name="Context-neutral edit",
        )
    )
    after_edit = session._observe_source_context()
    assert after_edit.source_context_id == before_id
    assert after_edit.source_context_revision == 0

    prepared_save = session._prepare_save(operation_id="context-neutral-save")
    assert isinstance(prepared_save, session_module._PreparedSave)
    session._complete_save(prepared_save, succeeded=True)
    assert session._observe_source_context().source_context_revision == 0

    undone = session.editing.undo(expected=session.editing.observe().version)
    assert undone.status is ProjectEditStatus.COMMITTED
    redone = session.editing.redo(expected=session.editing.observe().version)
    assert redone.status is ProjectEditStatus.COMMITTED
    assert session._observe_source_context().source_context_revision == 0


def test_asset_transaction_source_context_expectation_is_checked_before_prepare() -> None:
    current = make_asset()
    replacement = make_asset(name="Replacement")
    _, session = stage_session(
        suffix="asset-source-context-gate",
        project=project_with_asset(current),
    )
    expected_context = session._observe_source_context()
    transaction = asset_transaction(
        session,
        AssetChange(AssetPresentState(current), AssetPresentState(replacement)),
        transaction_id="asset-source-context-gate",
    )

    prepared_save = session._prepare_save_as(
        operation_id="asset-source-context-save-as",
        target=Path("E:/projects/asset-source-context-gate-save-as.movix"),
    )
    assert isinstance(prepared_save, session_module._PreparedSave)
    session._commit_save_as(prepared_save)
    before_rejection = session.observe()

    rejected = session._execute_asset_transaction(
        transaction,
        expected_source_context_id=expected_context.source_context_id,
        expected_source_context_revision=expected_context.source_context_revision,
    )

    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert rejected.error.details["reason"] == "source_context_changed"
    assert rejected.error.details["expected_source_context_id"] == expected_context.source_context_id
    assert rejected.error.details["actual_source_context_revision"] == 1
    after_rejection = session.observe()
    assert after_rejection.semantic_snapshot == before_rejection.semantic_snapshot
    assert after_rejection.state == before_rejection.state
    assert after_rejection.editing == before_rejection.editing


def test_asset_commit_gate_rechecks_source_context_after_successful_save_as() -> None:
    current = make_asset()
    replacement = make_asset(name="Replacement")
    _, session = stage_session(
        suffix="asset-source-context-commit-race",
        project=project_with_asset(current),
    )
    expected_context = session._observe_source_context()
    prepared = session._prepare_asset_transaction(
        asset_transaction(
            session,
            AssetChange(AssetPresentState(current), AssetPresentState(replacement)),
            transaction_id="asset-source-context-commit-race",
        ),
        expected_source_context_id=expected_context.source_context_id,
        expected_source_context_revision=expected_context.source_context_revision,
    )
    assert isinstance(prepared, PreparedProjectCommit)
    before_save_as = session.observe()
    prepared_save = session._prepare_save_as(
        operation_id="asset-source-context-commit-save-as",
        target=Path("E:/projects/asset-source-context-commit-race-new.movix"),
    )
    assert isinstance(prepared_save, session_module._PreparedSave)
    session._commit_save_as(prepared_save)

    rejected = session._commit_edit(
        prepared,
        expected_source_context_id=expected_context.source_context_id,
        expected_source_context_revision=expected_context.source_context_revision,
    )

    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert rejected.error.details == {
        "reason": "source_context_changed",
        "expected_source_context_id": expected_context.source_context_id,
        "expected_source_context_revision": expected_context.source_context_revision,
        "actual_source_context_id": expected_context.source_context_id,
        "actual_source_context_revision": expected_context.source_context_revision + 1,
    }
    after = session.observe()
    assert after.semantic_snapshot == before_save_as.semantic_snapshot
    assert after.state.project_revision == before_save_as.state.project_revision
    assert after.editing.history == before_save_as.editing.history
    assert after.editing.history.can_redo is False


def test_asset_commit_gate_maps_noneditable_state_without_project_stale_correlation() -> None:
    current = make_asset()
    replacement = make_asset(name="Replacement")
    _, session = stage_session(
        suffix="asset-noneditable-commit-race",
        project=project_with_asset(current),
    )
    edit = session.execute_editing(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(ReplaceProgramSettingsEdit(settings(width=1_280)),),
            name="Dirty before noneditable commit race",
        )
    )
    assert edit.status is ProjectEditStatus.COMMITTED
    expected_context = session._observe_source_context()
    prepared = session._prepare_asset_transaction(
        asset_transaction(
            session,
            AssetChange(AssetPresentState(current), AssetPresentState(replacement)),
            transaction_id="asset-noneditable-commit-race",
        ),
        expected_source_context_id=expected_context.source_context_id,
        expected_source_context_revision=expected_context.source_context_revision,
    )
    assert isinstance(prepared, PreparedProjectCommit)
    saving = session._prepare_save(operation_id="asset-noneditable-commit-save")
    assert isinstance(saving, session_module._PreparedSave)
    before_rejection = session.observe()

    rejected = session._commit_edit(
        prepared,
        expected_source_context_id=expected_context.source_context_id,
        expected_source_context_revision=expected_context.source_context_revision,
    )

    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.SESSION_NOT_EDITABLE
    assert rejected.error.details == {
        "reason": "session_not_editable",
        "status": session_module.ProjectSessionStatus.SAVING.value,
    }
    after_rejection = session.observe()
    assert after_rejection.semantic_snapshot == before_rejection.semantic_snapshot
    assert after_rejection.state.project_revision == before_rejection.state.project_revision
    assert after_rejection.editing.history == before_rejection.editing.history
    assert after_rejection.editing.history.can_redo is False
    session._complete_save(saving, cancelled=True)


@pytest.mark.parametrize("target_changed", (False, True))
def test_save_as_advances_source_context_once_only_when_path_or_source_facts_change(
    target_changed: bool,
) -> None:
    _, session = stage_session(suffix="source-context-save-as")
    before = session._observe_source_context()
    target = (
        Path("E:/projects/source-context-save-as-new.movix")
        if target_changed
        else before.path
    )
    prepared = session._prepare_save_as(
        operation_id="source-context-save-as-1",
        target=target,
    )
    assert isinstance(prepared, session_module._PreparedSave)
    committed = session._commit_save_as(prepared)
    assert committed.status is session_module.ProjectSessionOperationStatus.COMMITTED
    after = session._observe_source_context()
    assert after.source_context_id == before.source_context_id
    assert after.source_context_revision == (1 if target_changed else 0)
    assert after.path == target
    assert after.document_context.document_path == target.as_posix()

    same_again = session._prepare_save_as(
        operation_id="source-context-save-as-2",
        target=target,
    )
    assert isinstance(same_again, session_module._PreparedSave)
    session._commit_save_as(same_again)
    assert session._observe_source_context().source_context_revision == after.source_context_revision


def test_save_as_source_kind_change_advances_context_and_failure_cancel_do_not() -> None:
    _, legacy = stage_session(
        suffix="source-context-legacy",
        source_kind=session_module.DocumentSourceKind.LEGACY,
    )
    before = legacy._observe_source_context()
    failed = legacy._prepare_save_as(
        operation_id="source-context-failed",
        target=before.path,
    )
    assert isinstance(failed, session_module._PreparedSave)
    error = session_module.ProjectSessionError(
        session_module.ProjectSessionErrorCode.PUBLICATION_PLAN_MISMATCH,
        "expected publication failure",
        "save_as_publication",
        "source-context-failed",
        before.path,
    )
    rejected = legacy._complete_save(failed, error=error)
    assert rejected.status is session_module.ProjectSessionOperationStatus.REJECTED
    assert legacy._observe_source_context() == before

    cancelled = legacy._prepare_save_as(
        operation_id="source-context-cancelled",
        target=before.path,
    )
    assert isinstance(cancelled, session_module._PreparedSave)
    legacy._complete_save(cancelled, cancelled=True)
    assert legacy._observe_source_context() == before

    changed = legacy._prepare_save_as(
        operation_id="source-context-change-kind",
        target=before.path,
    )
    assert isinstance(changed, session_module._PreparedSave)
    legacy._commit_save_as(changed)
    after = legacy._observe_source_context()
    assert after.source_context_id == before.source_context_id
    assert after.source_context_revision == 1
    assert after.source_kind is session_module.DocumentSourceKind.CANONICAL
    assert after.source_schema == "movix.project.v0.3"


def test_new_session_issues_new_source_context_identity_at_revision_zero() -> None:
    _, first_session = stage_session(suffix="source-context-session-a")
    _, second_session = stage_session(suffix="source-context-session-b")
    first = first_session._observe_source_context()
    second = second_session._observe_source_context()
    assert first.session_id != second.session_id
    assert first.source_context_id != second.source_context_id
    assert first.source_context_revision == 0
    assert second.source_context_revision == 0
