from __future__ import annotations

from pathlib import Path

import pytest

from movix.app import (
    CloseProjectTabRequest,
    CommandId,
    CommandResultStatus,
    MediaImportConfirmation,
    MediaRemoveAssetConfirmation,
    NewWorkspaceProjectRequest,
    OpenWorkspaceProjectRequest,
    SaveWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    evaluate_media_asset_removal,
)
from movix.app.media_removal import MediaAssetRemovalReasonCode
from movix.core import (
    Asset,
    AudioStream,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProjectDocumentContext,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._project_codec import project_to_bytes
from movix.editing import ProjectEditStatus

from tests.core.support import (
    insert_av_clip,
    insert_media_clip,
    make_empty_project,
)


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


def _create_project(router: WorkspaceCommandRouter, path: Path) -> None:
    before = router.snapshot()
    created = router.dispatch(
        WorkspaceCommandInvocation(
            "remove-new-project",
            CommandId.DOCUMENT_NEW,
            before.workspace_revision,
        )
    )
    assert created.status is CommandResultStatus.DIALOG_REQUIRED
    result = router.continue_pending(
        continuation=created.continuation,
        payload=NewWorkspaceProjectRequest(
            "Remove Project",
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
            f"remove-import-{'-'.join(asset.id for asset in assets)}",
            CommandId.MEDIA_IMPORT,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=MediaImportConfirmation(assets, "remove-import-tx"),
        )
    )
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED


def _observe(workspace: Workspace, router: WorkspaceCommandRouter):
    target = router.snapshot().current_target
    assert target is not None
    return workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe()


def _dispatch_remove(
    router: WorkspaceCommandRouter,
    asset_id: str,
    *,
    transaction_id: str = "remove-asset-tx",
):
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"remove-{transaction_id}",
            CommandId.MEDIA_REMOVE_ASSET,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=MediaRemoveAssetConfirmation(asset_id, transaction_id),
        )
    )


def _write_project_with_clip(path: Path) -> tuple[str, str]:
    project = make_empty_project(
        name="Removal", project_id="remove-project"
    )
    asset = project.add_asset(
        asset_id="asset-used",
        name="Used Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/asset-used.mov",
        ),
        streams=(
            VideoStream(
                id="asset-used-video",
                duration=Time.seconds(2),
                frame_rate=FrameRate(25),
            ),
            AudioStream(
                id="asset-used-audio",
                duration=Time.seconds(2),
                sample_rate=48_000,
            ),
        ),
        confirmed_stream_ids=("asset-used-video", "asset-used-audio"),
    )
    project.add_asset(
        asset_id="asset-free",
        name="Free Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/asset-free.mov",
        ),
        streams=(
            VideoStream(
                id="asset-free-video",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
            ),
        ),
        confirmed_stream_ids=("asset-free-video",),
    )
    editor = project.edit_timeline(project.timeline.id)
    video_track = editor.add_track(
        track_id="video-track",
        name="V1",
        kind=TrackKind.MEDIA,
    )
    audio_track = editor.add_track(
        track_id="audio-track",
        name="A1",
        kind=TrackKind.MEDIA,
    )
    insert_media_clip(
        editor,
        project,
        track_id=video_track.id,
        clip_id="video-clip",
        asset_id=asset.id,
        stream_id="asset-used-video",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    insert_media_clip(
        editor,
        project,
        track_id=audio_track.id,
        clip_id="audio-clip",
        asset_id=asset.id,
        stream_id="asset-used-audio",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    path.write_bytes(
        project_to_bytes(
            project,
            target_context=ProjectDocumentContext(
                MediaPathFlavor.WINDOWS
                if path.drive
                else MediaPathFlavor.POSIX,
                str(path.resolve()).replace("\\", "/"),
            ),
        )
    )
    return asset.id, "asset-free"


def _open_project(path: Path) -> tuple[Workspace, WorkspaceCommandRouter]:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    start = router.dispatch(
        WorkspaceCommandInvocation(
            "remove-open",
            CommandId.DOCUMENT_OPEN,
            router.snapshot().workspace_revision,
        )
    )
    assert start.status is CommandResultStatus.DIALOG_REQUIRED
    opened = router.continue_pending(
        continuation=start.continuation,
        payload=OpenWorkspaceProjectRequest(
            path.resolve(),
            start.origin.captured_workspace_revision,
        ),
    )
    assert opened.status is CommandResultStatus.EXECUTED
    return workspace, router


def test_reference_check_covers_every_track_and_reports_exact_clips(
    tmp_path: Path,
) -> None:
    used_id, free_id = _write_project_with_clip(tmp_path / "check.movix")
    workspace, router = _open_project(tmp_path / "check.movix")
    project = _observe(workspace, router).project

    used = evaluate_media_asset_removal(project, asset_id=used_id)
    assert not used.accepted
    assert used.reason_codes == (
        MediaAssetRemovalReasonCode.ASSET_REFERENCED,
    )
    assert tuple(reference.clip_id for reference in used.references) == (
        "video-clip",
        "audio-clip",
    )
    assert tuple(reference.track_id for reference in used.references) == (
        "video-track",
        "audio-track",
    )
    assert all(
        reference.timeline_start == Time.zero()
        for reference in used.references
    )

    free = evaluate_media_asset_removal(project, asset_id=free_id)
    assert free.accepted
    assert free.asset_name == "Free Camera"
    assert free.references == ()

    missing = evaluate_media_asset_removal(project, asset_id="asset-absent")
    assert not missing.accepted
    assert missing.reason_codes == (
        MediaAssetRemovalReasonCode.ASSET_NOT_FOUND,
    )


def test_composite_clip_references_asset_once_and_router_rejects_removal(
    tmp_path: Path,
) -> None:
    project = make_empty_project(
        name="Composite removal", project_id="composite-remove"
    )
    asset = project.add_asset(
        asset_id="asset-av",
        name="Camera with sound",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/asset-av.mov"
        ),
        streams=(
            VideoStream(
                id="asset-av-video",
                duration=Time.seconds(2),
                frame_rate=FrameRate(25),
            ),
            AudioStream(
                id="asset-av-audio",
                duration=Time.seconds(2),
                sample_rate=48_000,
            ),
        ),
        confirmed_stream_ids=("asset-av-video", "asset-av-audio"),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="media-track", name="V1", kind=TrackKind.MEDIA)
    insert_av_clip(
        editor,
        video_track_id="media-track",
        asset_id=asset.id,
        video_stream_id="asset-av-video",
        audio_stream_id="asset-av-audio",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(1)),
        video_clip_id="clip-av",
    )
    path = tmp_path / "composite.movix"
    project.save_json(path)
    workspace, router = _open_project(path)
    before = _observe(workspace, router)

    check = evaluate_media_asset_removal(before.project, asset_id=asset.id)
    assert not check.accepted
    assert check.reason_codes == (
        MediaAssetRemovalReasonCode.ASSET_REFERENCED,
    )
    assert tuple(reference.clip_id for reference in check.references) == (
        "clip-av",
    )
    assert check.references[0].stream_id == "asset-av-video"

    result = _dispatch_remove(router, asset.id)
    assert result.status is CommandResultStatus.REJECTED
    assert result.command_rejection is not None
    assert dict(result.command_rejection.details)["referencing_clip_ids"] == (
        "clip-av"
    )
    after = _observe(workspace, router)
    assert after.project.assets == before.project.assets
    assert after.project.timeline == before.project.timeline
    assert after.state == before.state
    assert after.editing == before.editing


def test_referenced_asset_removal_is_rejected_without_any_side_effect(
    tmp_path: Path,
) -> None:
    used_id, _ = _write_project_with_clip(tmp_path / "reject.movix")
    workspace, router = _open_project(tmp_path / "reject.movix")
    before = _observe(workspace, router)

    result = _dispatch_remove(router, used_id)
    assert result.status is CommandResultStatus.REJECTED
    assert result.command_rejection is not None
    details = dict(result.command_rejection.details)
    assert details["reason_code"] == "asset_referenced"
    assert details["referencing_clip_ids"] == "video-clip,audio-clip"

    after = _observe(workspace, router)
    assert after.project.assets == before.project.assets
    assert after.project.timeline == before.project.timeline
    assert after.state == before.state
    assert after.editing == before.editing
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count
    )


def test_missing_asset_removal_is_rejected_without_history(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "missing.movix")
    _import(router, _asset("asset-a", "Camera A"))
    before = _observe(workspace, router)

    result = _dispatch_remove(
        router, "asset-absent", transaction_id="missing-tx"
    )
    assert result.status is CommandResultStatus.REJECTED
    assert result.command_rejection is not None
    assert dict(result.command_rejection.details)["reason_code"] == (
        "asset_not_found"
    )
    after = _observe(workspace, router)
    assert after.state == before.state
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count
    )


def test_unreferenced_removal_commits_one_entry_and_undo_restores_order(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "order.movix")
    _import(
        router,
        _asset("asset-a", "Camera A"),
        _asset("asset-b", "Camera B"),
        _asset("asset-c", "Camera C"),
    )
    before = _observe(workspace, router)
    assert tuple(asset.id for asset in before.project.assets) == (
        "asset-a",
        "asset-b",
        "asset-c",
    )

    result = _dispatch_remove(router, "asset-b", transaction_id="order-tx")
    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = _observe(workspace, router)
    assert tuple(asset.id for asset in after.project.assets) == (
        "asset-a",
        "asset-c",
    )
    removed = before.project.assets[1]
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.state.is_dirty
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
    assert after.editing.history.next_undo is not None
    assert after.editing.history.next_undo.impact_summary == ("asset-b",)

    undone = workspace.get_project_session(
        tab_id=router.snapshot().current_target.tab_id,
        session_id=router.snapshot().current_target.session_id,
    ).editing.undo(expected=after.editing.version)
    assert undone.status is ProjectEditStatus.COMMITTED
    restored = _observe(workspace, router)
    assert restored.project.assets == before.project.assets
    assert restored.project.assets[1] == removed

    redone = workspace.get_project_session(
        tab_id=router.snapshot().current_target.tab_id,
        session_id=router.snapshot().current_target.session_id,
    ).editing.redo(expected=restored.editing.version)
    assert redone.status is ProjectEditStatus.COMMITTED
    assert tuple(
        asset.id for asset in _observe(workspace, router).project.assets
    ) == ("asset-a", "asset-c")


def test_removal_survives_save_close_and_reopen(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    path = tmp_path / "persisted.movix"
    _create_project(router, path)
    _import(
        router,
        _asset("asset-a", "Camera A"),
        _asset("asset-b", "Camera B"),
    )
    result = _dispatch_remove(router, "asset-a", transaction_id="persist-tx")
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED

    target = router.snapshot().current_target
    assert target is not None
    saved = router.dispatch(
        WorkspaceCommandInvocation(
            "remove-save",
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
    target = router.snapshot().current_target
    assert target is not None
    closed = router.dispatch(
        WorkspaceCommandInvocation(
            "remove-close",
            CommandId.DOCUMENT_CLOSE,
            router.snapshot().workspace_revision,
            target=target,
            payload=CloseProjectTabRequest(
                target.tab_id,
                target.session_id,
                router.snapshot().workspace_revision,
                target.expected_tab_revision,
                target.expected_session_revision,
                target.runtime_id,
                target.expected_runtime_revision,
                target.runtime_generation,
            ),
        )
    )
    assert closed.status is CommandResultStatus.EXECUTED
    reopened, reopened_router = _open_project(path)
    project = _observe(reopened, reopened_router).project
    assert tuple(asset.id for asset in project.assets) == ("asset-b",)
    assert not _observe(reopened, reopened_router).state.is_dirty


def test_removal_command_state_and_confirmation_validation(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "state.movix")
    _import(router, _asset("asset-a", "Camera A"))

    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    state = snapshot.state_for(CommandId.MEDIA_REMOVE_ASSET)
    assert state.enabled

    with pytest.raises(ValueError):
        MediaRemoveAssetConfirmation("", "tx")
    with pytest.raises(ValueError):
        MediaRemoveAssetConfirmation("asset-a", "")


def test_stale_remove_after_another_project_change_is_rejected(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "stale.movix")
    _import(
        router,
        _asset("asset-a", "Camera A"),
        _asset("asset-b", "Camera B"),
    )
    stale_target = router.snapshot().current_target
    assert stale_target is not None
    # A second import advances the Project revision after the target was
    # captured, so the frozen confirmation can no longer commit.
    _import(router, _asset("asset-c", "Camera C"))
    before = _observe(workspace, router)
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "remove-stale",
            CommandId.MEDIA_REMOVE_ASSET,
            router.snapshot().workspace_revision,
            target=stale_target,
            payload=MediaRemoveAssetConfirmation("asset-a", "stale-tx"),
        )
    )
    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    after = _observe(workspace, router)
    assert after.project.assets == before.project.assets
    assert after.state == before.state
    assert after.editing == before.editing


def test_remove_asset_does_not_delete_clip_or_link(  # noqa: D103 - descriptive
    tmp_path: Path,
) -> None:
    used_id, _ = _write_project_with_clip(tmp_path / "cascade.movix")
    workspace, router = _open_project(tmp_path / "cascade.movix")
    before = _observe(workspace, router)
    clip_ids = {
        item.id
        for track in before.project.timeline.tracks
        for item in track.items
    }
    result = _dispatch_remove(router, used_id, transaction_id="cascade-tx")
    assert result.status is CommandResultStatus.REJECTED
    after = _observe(workspace, router)
    assert {
        item.id
        for track in after.project.timeline.tracks
        for item in track.items
    } == clip_ids
    assert after.project.timeline.tracks == before.project.timeline.tracks
