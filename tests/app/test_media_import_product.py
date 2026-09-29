from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    CommandId,
    CommandResultStatus,
    CloseProjectTabRequest,
    MediaImportConfirmation,
    NewWorkspaceProjectRequest,
    OpenWorkspaceProjectRequest,
    SaveWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.core import (
    Asset,
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.editing import ProjectEditStatus

from tests.preflight.expected_media_support import expected_media_baseline


def _settings() -> ProgramSettings:
    return ProgramSettings(
        FrameRate(30, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def _create_project(
    router: WorkspaceCommandRouter,
    path: Path,
) -> None:
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "new-media-project-dialog",
            CommandId.DOCUMENT_NEW,
            before.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    result = router.continue_pending(
        continuation=initial.continuation,
        payload=NewWorkspaceProjectRequest(
            "Media Import Project",
            "Program",
            "Timeline",
            path.resolve(),
            False,
            _settings(),
            initial.origin.captured_workspace_revision,
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED


def _asset(asset_id: str, *, confirmed: tuple[str, ...] | None = None) -> Asset:
    streams = (
        VideoStream(
            id=f"{asset_id}-video",
            duration=Time.seconds(10),
            frame_rate=FrameRate(30, 1),
            binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
        ),
        AudioStream(
            id=f"{asset_id}-audio",
            duration=Time.seconds(10),
            sample_rate=48_000,
            binding=ContainerStreamBinding(2, StreamKind.AUDIO, None),
        ),
    )
    return Asset(
        id=asset_id,
        name=asset_id,
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            f"/media/{asset_id}.mp4",
        ),
        expected_media_baseline=expected_media_baseline(),
        streams=streams,
        confirmed_stream_ids=confirmed,
    )


def _dispatch_import(
    router: WorkspaceCommandRouter,
    confirmation: MediaImportConfirmation,
):
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"import-{confirmation.transaction_id}",
            CommandId.MEDIA_IMPORT,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=confirmation,
        )
    )


def test_media_import_is_one_atomic_history_transaction_with_undo_redo(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "import.movix")
    confirmation = MediaImportConfirmation(
        (_asset("asset-a", confirmed=("asset-a-audio",)), _asset("asset-b")),
        "media-transaction-1",
    )

    result = _dispatch_import(router, confirmation)

    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    target = router.snapshot().current_target
    assert target is not None
    observation = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe()
    assert observation.project is not None
    assert tuple(asset.id for asset in observation.project.assets) == (
        "asset-a",
        "asset-b",
    )
    assert observation.project.assets[0].confirmed_stream_ids == ("asset-a-audio",)
    assert observation.project.timeline.tracks == ()
    assert observation.state.project_revision == 1
    assert observation.state.is_dirty
    assert observation.editing.history.cursor == 1

    undo_target = router.snapshot().current_target
    assert undo_target is not None
    undone = router.dispatch(
        WorkspaceCommandInvocation(
            "media-undo",
            CommandId.EDIT_UNDO,
            router.snapshot().workspace_revision,
            target=undo_target,
        )
    )
    assert undone.status is CommandResultStatus.EXECUTED
    assert workspace.get_project_session(
        tab_id=undo_target.tab_id,
        session_id=undo_target.session_id,
    ).observe().project.assets == ()

    redo_target = router.snapshot().current_target
    assert redo_target is not None
    redone = router.dispatch(
        WorkspaceCommandInvocation(
            "media-redo",
            CommandId.EDIT_REDO,
            router.snapshot().workspace_revision,
            target=redo_target,
        )
    )
    assert redone.status is CommandResultStatus.EXECUTED
    assert tuple(
        asset.id
        for asset in workspace.get_project_session(
            tab_id=redo_target.tab_id,
            session_id=redo_target.session_id,
        ).observe().project.assets
    ) == ("asset-a", "asset-b")


def test_media_import_partial_failure_and_stale_or_modal_results_leave_no_partial_asset(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "import.movix")
    first = _dispatch_import(
        router,
        MediaImportConfirmation((_asset("asset-existing"),), "media-first"),
    )
    assert first.status is CommandResultStatus.EXECUTED
    before = router.snapshot().current_target
    assert before is not None

    partial = _dispatch_import(
        router,
        MediaImportConfirmation(
            (_asset("asset-new"), _asset("asset-existing")),
            "media-partial",
        ),
    )
    assert partial.status is CommandResultStatus.OWNER_ERROR
    assert partial.owner_error is not None
    assert partial.owner_error.code == "transaction_failed"
    project = workspace.get_project_session(
        tab_id=before.tab_id,
        session_id=before.session_id,
    ).observe().project
    assert project is not None
    assert tuple(asset.id for asset in project.assets) == ("asset-existing",)

    drift = _dispatch_import(
        router,
        MediaImportConfirmation((_asset("asset-drift"),), "media-drift"),
    )
    assert drift.status is CommandResultStatus.EXECUTED
    current_project = workspace.get_project_session(
        tab_id=before.tab_id,
        session_id=before.session_id,
    ).observe().project
    assert current_project is not None
    assert tuple(asset.id for asset in current_project.assets) == (
        "asset-existing",
        "asset-drift",
    )

    stale = router.dispatch(
        WorkspaceCommandInvocation(
            "media-stale",
            CommandId.MEDIA_IMPORT,
            router.snapshot().workspace_revision,
            target=before,
            payload=MediaImportConfirmation((_asset("asset-stale"),), "stale"),
        )
    )
    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    current_project = workspace.get_project_session(
        tab_id=before.tab_id,
        session_id=before.session_id,
    ).observe().project
    assert current_project is not None
    assert tuple(asset.id for asset in current_project.assets) == (
        "asset-existing",
        "asset-drift",
    )

    router.update_application_interaction(modal_active=True)
    modal = router.dispatch(
        WorkspaceCommandInvocation(
            "media-modal",
            CommandId.MEDIA_IMPORT,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
            payload=MediaImportConfirmation((_asset("asset-modal"),), "modal"),
        )
    )
    assert modal.status is CommandResultStatus.REJECTED
    router.update_application_interaction(modal_active=False)
    current_project = workspace.get_project_session(
        tab_id=before.tab_id,
        session_id=before.session_id,
    ).observe().project
    assert current_project is not None
    assert tuple(asset.id for asset in current_project.assets) == (
        "asset-existing",
        "asset-drift",
    )


@pytest.mark.parametrize(
    "field",
    (
        "tab_id",
        "session_id",
        "runtime_id",
        "runtime_generation",
        "expected_tab_revision",
        "expected_session_revision",
        "expected_project_revision",
        "expected_runtime_revision",
        "expected_command_revision",
    ),
)
def test_media_import_rejects_stale_exact_target_correlation(
    tmp_path: Path,
    field: str,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "exact-target.movix")
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None
    before = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe()
    before_snapshot = create_project_semantic_snapshot(before.project)
    value = (
        f"stale-{field}"
        if field in {"tab_id", "session_id", "runtime_id"}
        else getattr(target, field) + 1
    )
    stale_target = replace(target, **{field: value})

    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"stale-{field}",
            CommandId.MEDIA_IMPORT,
            snapshot.workspace_revision,
            target=stale_target,
            payload=MediaImportConfirmation(
                (_asset(f"asset-{field}"),),
                f"transaction-{field}",
            ),
        )
    )

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    after = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe()
    assert create_project_semantic_snapshot(after.project) == before_snapshot
    assert after.state == before.state
    assert after.editing == before.editing


def test_media_import_save_close_reopen_preserves_asset_and_confirmation(
    tmp_path: Path,
) -> None:
    project_path = tmp_path / "saved-import.movix"
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, project_path)
    imported = _asset("asset-persisted", confirmed=("asset-persisted-audio",))
    committed = _dispatch_import(
        router,
        MediaImportConfirmation((imported,), "media-persisted"),
    )
    assert committed.status is CommandResultStatus.EXECUTED
    target = router.snapshot().current_target
    assert target is not None
    saved = router.dispatch(
        WorkspaceCommandInvocation(
            "media-save",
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
    assert saved.status is CommandResultStatus.EXECUTED
    assert project_path.exists()

    close_target = router.snapshot().current_target
    assert close_target is not None
    closed = router.dispatch(
        WorkspaceCommandInvocation(
            "media-close",
            CommandId.DOCUMENT_CLOSE,
            router.snapshot().workspace_revision,
            target=close_target,
            payload=CloseProjectTabRequest(
                close_target.tab_id,
                close_target.session_id,
                router.snapshot().workspace_revision,
                close_target.expected_tab_revision,
                close_target.expected_session_revision,
                close_target.runtime_id,
                close_target.expected_runtime_revision,
                close_target.runtime_generation,
            ),
        )
    )
    assert closed.status is CommandResultStatus.EXECUTED
    assert workspace.observe().tabs == ()

    opened = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "media-reopen-dialog",
            CommandId.DOCUMENT_OPEN,
            opened.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    reopened = router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            project_path.resolve(),
            initial.origin.captured_workspace_revision,
        ),
    )
    assert reopened.status is CommandResultStatus.EXECUTED
    target = router.snapshot().current_target
    assert target is not None
    restored = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe()
    assert restored.project is not None
    assert restored.project.assets[0].id == imported.id
    assert restored.project.assets[0].streams == imported.streams
    assert restored.project.assets[0].confirmed_stream_ids == (
        "asset-persisted-audio",
    )


def test_media_import_multi_asset_batch_saves_and_reopens(
    tmp_path: Path,
) -> None:
    project_path = tmp_path / "batch.movix"
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, project_path)
    imported = (
        _asset("asset-a", confirmed=("asset-a-audio",)),
        _asset("asset-b"),
    )
    committed = _dispatch_import(
        router,
        MediaImportConfirmation(imported, "batch-transaction"),
    )
    assert committed.status is CommandResultStatus.EXECUTED
    target = router.snapshot().current_target
    assert target is not None
    observation = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe()
    # One effective set is exactly one history transaction.
    assert observation.editing.history.cursor == 1
    assert observation.state.project_revision == 1
    assert observation.state.is_dirty

    saved = router.dispatch(
        WorkspaceCommandInvocation(
            "batch-save",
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
    assert saved.status is CommandResultStatus.EXECUTED
    assert project_path.exists()
    assert not workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe().state.is_dirty

    close_target = router.snapshot().current_target
    assert close_target is not None
    closed = router.dispatch(
        WorkspaceCommandInvocation(
            "batch-close",
            CommandId.DOCUMENT_CLOSE,
            router.snapshot().workspace_revision,
            target=close_target,
            payload=CloseProjectTabRequest(
                close_target.tab_id,
                close_target.session_id,
                router.snapshot().workspace_revision,
                close_target.expected_tab_revision,
                close_target.expected_session_revision,
                close_target.runtime_id,
                close_target.expected_runtime_revision,
                close_target.runtime_generation,
            ),
        )
    )
    assert closed.status is CommandResultStatus.EXECUTED

    opened = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "batch-reopen-dialog",
            CommandId.DOCUMENT_OPEN,
            opened.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    reopened = router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            project_path.resolve(),
            initial.origin.captured_workspace_revision,
        ),
    )
    assert reopened.status is CommandResultStatus.EXECUTED
    target = router.snapshot().current_target
    assert target is not None
    restored = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe()
    assert restored.project is not None
    assert tuple(asset.id for asset in restored.project.assets) == (
        "asset-a",
        "asset-b",
    )
    assert restored.project.assets[0].confirmed_stream_ids == (
        "asset-a-audio",
    )
    assert restored.project.assets[0].streams == imported[0].streams
    assert restored.project.assets[1].streams == imported[1].streams


def test_media_import_is_scoped_to_the_target_tab_only(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "tab-a.movix")
    tab_a = workspace.observe().tabs[0]
    _create_project(router, tmp_path / "tab-b.movix")
    state = workspace.observe()
    assert len(state.tabs) == 2
    tab_b = next(tab for tab in state.tabs if tab.tab_id != tab_a.tab_id)

    result = _dispatch_import(
        router,
        MediaImportConfirmation((_asset("asset-b"),), "tab-b-import"),
    )

    assert result.status is CommandResultStatus.EXECUTED
    project_a = workspace.get_project_session(
        tab_id=tab_a.tab_id,
        session_id=tab_a.session_id,
    ).observe()
    project_b = workspace.get_project_session(
        tab_id=tab_b.tab_id,
        session_id=tab_b.session_id,
    ).observe()
    assert project_a.project is not None
    assert project_b.project is not None
    assert project_a.project.assets == ()
    assert project_a.state.project_revision == 0
    assert not project_a.state.is_dirty
    assert tuple(
        asset.id for asset in project_b.project.assets
    ) == ("asset-b",)
    assert project_b.state.project_revision == 1
