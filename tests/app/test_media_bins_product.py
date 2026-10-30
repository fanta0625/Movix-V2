"""Product-level Media Bin organization and Asset metadata commands.

These tests exercise the unique ``WorkspaceCommandRouter``: bin creation,
rename, deletion with content promotion, batch Asset moves and low-risk metadata
overrides all commit exactly one Project transaction through
``ProjectSession``, reject stale/illegal payloads with zero side effects, and
survive Undo/Redo and Save/Reopen.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.app import (
    CommandId,
    CommandResultStatus,
    MediaBinDeletionReasonCode,
    MediaCreateBinCommandPayload,
    MediaDeleteBinCommandPayload,
    MediaImportConfirmation,
    MediaMoveAssetsCommandPayload,
    MediaRenameBinCommandPayload,
    MediaSetAssetMetadataCommandPayload,
    NewWorkspaceProjectRequest,
    SaveWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    evaluate_media_bin_deletion,
)
from movix.core import (
    Asset,
    AssetUserMetadata,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaBin,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Time,
    VideoStream,
)
from movix.editing import ProjectEditStatus

from tests.core.support import make_empty_project


def _settings() -> ProgramSettings:
    from fractions import Fraction

    return ProgramSettings(
        FrameRate(30, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def _asset(asset_id: str, name: str) -> Asset:
    return Asset(
        id=asset_id,
        name=name,
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            f"/media/{asset_id}.mov",
        ),
        streams=(
            VideoStream(
                id=f"{asset_id}-video",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
            ),
        ),
        confirmed_stream_ids=(f"{asset_id}-video",),
    )


def _new_project(router: WorkspaceCommandRouter, path: Path) -> None:
    before = router.snapshot()
    created = router.dispatch(
        WorkspaceCommandInvocation(
            "bins-new-project",
            CommandId.DOCUMENT_NEW,
            before.workspace_revision,
        )
    )
    assert created.status is CommandResultStatus.DIALOG_REQUIRED
    result = router.continue_pending(
        continuation=created.continuation,
        payload=NewWorkspaceProjectRequest(
            "Bins",
            "Program",
            "Timeline",
            path.resolve(),
            False,
            _settings(),
            created.origin.captured_workspace_revision,
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED


def _import(router: WorkspaceCommandRouter, *assets: Asset) -> None:
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "bins-import",
            CommandId.MEDIA_IMPORT,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=MediaImportConfirmation(assets, "bins-import-tx"),
        )
    )
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED


def _dispatch(
    router: WorkspaceCommandRouter,
    command_id: CommandId,
    payload: object,
    *,
    invocation_id: str = "bins-invocation",
):
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            invocation_id,
            command_id,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=payload,
        )
    )


def _project(workspace: Workspace, router: WorkspaceCommandRouter):
    target = router.snapshot().current_target
    assert target is not None
    observation = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe()
    return observation.project, observation


def _setup(tmp_path: Path, *asset_ids: str):
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _new_project(router, tmp_path / "bins.movix")
    if asset_ids:
        _import(
            router,
            *(_asset(asset_id, f"Camera {asset_id}") for asset_id in asset_ids),
        )
    return workspace, router


def _create_bin(
    router: WorkspaceCommandRouter,
    bin_id: str,
    name: str,
    parent_id: str | None = None,
):
    return _dispatch(
        router,
        CommandId.MEDIA_CREATE_BIN,
        MediaCreateBinCommandPayload(bin_id, name, parent_id),
        invocation_id=f"create-{bin_id}",
    )


def test_create_rename_and_delete_bin_through_the_router(tmp_path: Path) -> None:
    workspace, router = _setup(tmp_path, "a", "b")
    created = _create_bin(router, "bin-footage", "Footage")
    assert created.status is CommandResultStatus.EXECUTED
    project, observation = _project(workspace, router)
    assert tuple(value.id for value in project.media_bins) == ("bin-footage",)
    assert observation.state.is_dirty
    assert observation.editing.history.entry_count == 2

    renamed = _dispatch(
        router,
        CommandId.MEDIA_RENAME_BIN,
        MediaRenameBinCommandPayload("bin-footage", "Source"),
        invocation_id="rename-bin",
    )
    assert renamed.status is CommandResultStatus.EXECUTED
    assert _project(workspace, router)[0].get_media_bin("bin-footage").name == (
        "Source"
    )

    deleted = _dispatch(
        router,
        CommandId.MEDIA_DELETE_BIN,
        MediaDeleteBinCommandPayload("bin-footage", "delete-bin-tx"),
        invocation_id="delete-bin",
    )
    assert deleted.status is CommandResultStatus.EXECUTED
    project, observation = _project(workspace, router)
    assert project.media_bins == ()
    assert observation.editing.history.entry_count == 4

    undo = _dispatch(router, CommandId.EDIT_UNDO, None, invocation_id="undo-1")
    assert undo.status is CommandResultStatus.EXECUTED
    assert _project(workspace, router)[0].get_media_bin("bin-footage").name == (
        "Source"
    )


def test_duplicate_sibling_name_is_rejected_without_a_transaction(
    tmp_path: Path,
) -> None:
    workspace, router = _setup(tmp_path)
    _create_bin(router, "bin-a", "Footage")
    _, before = _project(workspace, router)
    result = _create_bin(router, "bin-b", "footage")
    assert result.status is CommandResultStatus.OWNER_ERROR
    project, after = _project(workspace, router)
    assert tuple(value.id for value in project.media_bins) == ("bin-a",)
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history.entry_count == before.editing.history.entry_count


def test_batch_move_assets_is_one_transaction_and_no_op_aware(
    tmp_path: Path,
) -> None:
    workspace, router = _setup(tmp_path, "a", "b", "c")
    _create_bin(router, "bin-audio", "Audio")
    _, before = _project(workspace, router)
    moved = _dispatch(
        router,
        CommandId.MEDIA_MOVE_ASSETS,
        MediaMoveAssetsCommandPayload(("a", "b"), "bin-audio"),
        invocation_id="move-assets",
    )
    assert moved.status is CommandResultStatus.EXECUTED
    project, after = _project(workspace, router)
    assert project.get_asset("a").media_bin_id == "bin-audio"
    assert project.get_asset("b").media_bin_id == "bin-audio"
    assert project.get_asset("c").media_bin_id is None
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1

    repeated = _dispatch(
        router,
        CommandId.MEDIA_MOVE_ASSETS,
        MediaMoveAssetsCommandPayload(("a", "b"), "bin-audio"),
        invocation_id="move-assets-again",
    )
    assert repeated.status is CommandResultStatus.EXECUTED
    assert repeated.project_edit_result is not None
    assert repeated.project_edit_result.status is ProjectEditStatus.NO_OP
    _, repeated_state = _project(workspace, router)
    assert (
        repeated_state.editing.history.entry_count
        == after.editing.history.entry_count
    )


def test_move_to_a_deleted_bin_rejects_the_whole_batch(tmp_path: Path) -> None:
    workspace, router = _setup(tmp_path, "a", "b")
    result = _dispatch(
        router,
        CommandId.MEDIA_MOVE_ASSETS,
        MediaMoveAssetsCommandPayload(("a", "b"), "bin-missing"),
        invocation_id="move-missing",
    )
    assert result.status is CommandResultStatus.OWNER_ERROR
    project, _ = _project(workspace, router)
    assert all(asset.media_bin_id is None for asset in project.assets)


def test_delete_non_empty_bin_promotes_contents_in_one_commit(
    tmp_path: Path,
) -> None:
    workspace, router = _setup(tmp_path, "a")
    _create_bin(router, "bin-parent", "Parent")
    _create_bin(router, "bin-child", "Child", "bin-parent")
    _dispatch(
        router,
        CommandId.MEDIA_MOVE_ASSETS,
        MediaMoveAssetsCommandPayload(("a",), "bin-parent"),
        invocation_id="move-parent",
    )
    project, before = _project(workspace, router)
    check = evaluate_media_bin_deletion(project, bin_id="bin-parent")
    assert check.accepted
    assert check.impact is not None
    assert check.impact.child_bin_ids == ("bin-child",)
    assert check.impact.member_asset_ids == ("a",)
    assert check.impact.parent_id is None

    result = _dispatch(
        router,
        CommandId.MEDIA_DELETE_BIN,
        MediaDeleteBinCommandPayload("bin-parent", "delete-parent-tx"),
        invocation_id="delete-parent",
    )
    assert result.status is CommandResultStatus.EXECUTED
    promoted, after = _project(workspace, router)
    assert tuple(value.id for value in promoted.media_bins) == ("bin-child",)
    assert promoted.get_media_bin("bin-child").parent_id is None
    assert promoted.get_asset("a").media_bin_id is None
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1
    # Timeline/Asset identity is untouched by organization.
    assert [asset.id for asset in promoted.assets] == ["a"]


def test_delete_stale_bin_is_blocked_before_any_transaction(
    tmp_path: Path,
) -> None:
    workspace, router = _setup(tmp_path)
    _create_bin(router, "bin-a", "One")
    _dispatch(
        router,
        CommandId.MEDIA_DELETE_BIN,
        MediaDeleteBinCommandPayload("bin-a", "delete-first"),
        invocation_id="delete-first",
    )
    _, before = _project(workspace, router)
    stale = _dispatch(
        router,
        CommandId.MEDIA_DELETE_BIN,
        MediaDeleteBinCommandPayload("bin-a", "delete-second"),
        invocation_id="delete-second",
    )
    assert stale.status is CommandResultStatus.REJECTED
    rejection = stale.command_rejection
    assert rejection is not None
    assert ("reason_code", MediaBinDeletionReasonCode.BIN_NOT_FOUND.value) in (
        rejection.details
    )
    _, after = _project(workspace, router)
    assert after.state.project_revision == before.state.project_revision


def test_asset_metadata_commit_clear_and_undo(tmp_path: Path) -> None:
    workspace, router = _setup(tmp_path, "a")
    original = _project(workspace, router)[0].get_asset("a")
    result = _dispatch(
        router,
        CommandId.MEDIA_SET_ASSET_METADATA,
        MediaSetAssetMetadataCommandPayload(
            "a",
            AssetUserMetadata(
                display_name="Hero shot",
                notes="keep the second take",
                tags=("drone", "B-roll"),
            ),
            "metadata-tx",
        ),
        invocation_id="metadata",
    )
    assert result.status is CommandResultStatus.EXECUTED
    updated = _project(workspace, router)[0].get_asset("a")
    assert updated.display_name == "Hero shot"
    assert updated.user_metadata.tags == ("drone", "B-roll")
    # Media facts are never derived from user text.
    assert updated.name == original.name
    assert updated.streams == original.streams
    assert updated.semantic_media_target == original.semantic_media_target

    cleared = _dispatch(
        router,
        CommandId.MEDIA_SET_ASSET_METADATA,
        MediaSetAssetMetadataCommandPayload("a", None, "metadata-clear-tx"),
        invocation_id="metadata-clear",
    )
    assert cleared.status is CommandResultStatus.EXECUTED
    cleared_asset = _project(workspace, router)[0].get_asset("a")
    assert cleared_asset.user_metadata.is_empty
    assert cleared_asset.display_name == original.name

    undo = _dispatch(router, CommandId.EDIT_UNDO, None, invocation_id="undo-meta")
    assert undo.status is CommandResultStatus.EXECUTED
    assert (
        _project(workspace, router)[0].get_asset("a").display_name
        == "Hero shot"
    )


def test_metadata_rejects_invalid_value_without_a_transaction(
    tmp_path: Path,
) -> None:
    workspace, router = _setup(tmp_path, "a")
    _, before = _project(workspace, router)
    with pytest.raises(Exception):
        MediaSetAssetMetadataCommandPayload(
            "a", AssetUserMetadata(tags=("bad,tag",))
        )
    result = _dispatch(
        router,
        CommandId.MEDIA_SET_ASSET_METADATA,
        MediaSetAssetMetadataCommandPayload("asset-missing", None),
        invocation_id="metadata-missing",
    )
    assert result.status is CommandResultStatus.OWNER_ERROR
    _, after = _project(workspace, router)
    assert after.state.project_revision == before.state.project_revision


def test_save_and_reopen_restores_organization(tmp_path: Path) -> None:
    workspace, router = _setup(tmp_path, "a", "b")
    _create_bin(router, "bin-parent", "Parent")
    _create_bin(router, "bin-child", "Child", "bin-parent")
    _dispatch(
        router,
        CommandId.MEDIA_MOVE_ASSETS,
        MediaMoveAssetsCommandPayload(("a",), "bin-child"),
        invocation_id="move-child",
    )
    _dispatch(
        router,
        CommandId.MEDIA_SET_ASSET_METADATA,
        MediaSetAssetMetadataCommandPayload(
            "a", AssetUserMetadata(display_name="Hero", tags=("drone",))
        ),
        invocation_id="metadata-save",
    )
    target = router.snapshot().current_target
    assert target is not None
    saved = router.dispatch(
        WorkspaceCommandInvocation(
            "bins-save",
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
    project, _ = _project(workspace, router)
    path = tmp_path / "bins.movix"
    reopened = make_empty_project(name="other", project_id="other-project")
    reopened = type(reopened).load_json(path)
    assert reopened.media_bins == project.media_bins
    assert reopened.assets == project.assets


def test_import_files_new_assets_into_the_explicit_target_bin(
    tmp_path: Path,
) -> None:
    workspace, router = _setup(tmp_path)
    _create_bin(router, "bin-footage", "Footage")
    _import(router, _asset("imported", "Imported"))
    project, _ = _project(workspace, router)
    assert project.get_asset("imported").media_bin_id is None
    # The Router accepts Assets that already carry the target bin identity.
    targeted = Asset(
        id="targeted",
        name="Targeted",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/targeted.mov"
        ),
        streams=(
            VideoStream(
                id="targeted-video",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
            ),
        ),
        confirmed_stream_ids=("targeted-video",),
        media_bin_id="bin-footage",
    )
    _import(router, targeted)
    project, _ = _project(workspace, router)
    assert project.get_asset("targeted").media_bin_id == "bin-footage"
    # An import whose bin was deleted is rejected as a whole.
    stale = Asset(
        id="stale",
        name="Stale",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/stale.mov"
        ),
        streams=(
            VideoStream(
                id="stale-video",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
            ),
        ),
        confirmed_stream_ids=("stale-video",),
        media_bin_id="bin-missing",
    )
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    rejected = router.dispatch(
        WorkspaceCommandInvocation(
            "bins-import-stale",
            CommandId.MEDIA_IMPORT,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=MediaImportConfirmation((stale,), "stale-import-tx"),
        )
    )
    assert rejected.status is CommandResultStatus.OWNER_ERROR
    project, _ = _project(workspace, router)
    assert all(asset.id != "stale" for asset in project.assets)
