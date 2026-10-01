from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    CommandId,
    CommandResultStatus,
    CloseProjectTabRequest,
    MediaRelinkConfirmation,
    MediaRelinkReasonCode,
    NewWorkspaceProjectRequest,
    OpenWorkspaceProjectRequest,
    SaveWorkspaceProjectAsRequest,
    SaveWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    evaluate_media_relink_candidate,
)
from movix.core import (
    Asset,
    AudioStream,
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    PhysicalStreamSignature,
    ProjectDocumentContext,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core._project_codec import project_to_bytes
from movix.editing import ProjectEditStatus
from movix.media import (
    AssetObservedMedia,
    MediaLocationObservation,
    MediaObservationScope,
    MediaUriKind,
)

from tests.core.support import insert_av_clip, make_empty_project
from tests.preflight.expected_media_support import (
    expected_media_baseline,
    media_batch,
    media_delivery,
    project_with_video,
)


def _settings() -> ProgramSettings:
    return ProgramSettings(
        FrameRate(30, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def _create_project(router: WorkspaceCommandRouter, path: Path) -> None:
    before = router.snapshot()
    opened = router.dispatch(
        WorkspaceCommandInvocation(
            "relink-new-project",
            CommandId.DOCUMENT_NEW,
            before.workspace_revision,
        )
    )
    assert opened.status is CommandResultStatus.DIALOG_REQUIRED
    created = router.continue_pending(
        continuation=opened.continuation,
        payload=NewWorkspaceProjectRequest(
            "Relink Project",
            "Program",
            "Timeline",
            path.resolve(),
            False,
            _settings(),
            opened.origin.captured_workspace_revision,
        ),
    )
    assert created.status is CommandResultStatus.EXECUTED


def _asset(
    asset_id: str,
    *,
    baseline: ExpectedMediaBaseline | None,
) -> Asset:
    stream_id = f"{asset_id}-video"
    return Asset(
        id=asset_id,
        name="Relink Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            f"/media/{asset_id}.mov",
        ),
        expected_media_baseline=baseline,
        streams=(
            VideoStream(
                id=stream_id,
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
                metadata={"movix.stream": {"role": "picture"}},
            ),
        ),
        confirmed_stream_ids=(stream_id,),
        metadata={"movix.asset": {"role": "camera"}},
    )


def _import(router: WorkspaceCommandRouter, asset: Asset) -> None:
    from movix.app import MediaImportConfirmation

    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"relink-import-{asset.id}",
            CommandId.MEDIA_IMPORT,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=MediaImportConfirmation((asset,), f"import-{asset.id}"),
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED


def _delivery_for_candidate(
    workspace: Workspace,
    router: WorkspaceCommandRouter,
    asset: Asset,
    candidate: LocalSemanticMediaTarget,
    *,
    signature: ExpectedMediaBaseline | None = None,
):
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    observed = session.observe()
    context = session._observe_source_context()
    location = MediaLocationObservation(
        candidate.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        candidate.resolved_location_key,
    )
    observation = AssetObservedMedia(
        asset.id,
        location,
        expected_media_baseline() if signature is None else signature,
    )
    delivery = media_delivery(
        asset,
        observation,
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
        project_id=observed.project.id,
        project_revision=observed.state.project_revision,
        source_context_id=context.source_context_id,
        source_context_revision=context.source_context_revision,
        target=candidate,
    )
    batch = media_batch((delivery,))
    scope = MediaObservationScope(
        target.tab_id,
        target.session_id,
        target.runtime_id,
        target.runtime_generation,
        observed.project.id,
        observed.state.project_revision,
        context.source_context_id,
        context.source_context_revision,
    )
    return batch, scope, observed.project


def _check(
    workspace: Workspace,
    router: WorkspaceCommandRouter,
    candidate: LocalSemanticMediaTarget,
    *,
    signature: ExpectedMediaBaseline | None = None,
):
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    project = session.observe().project
    asset = project.assets[0]
    delivery, scope, _ = _delivery_for_candidate(
        workspace,
        router,
        asset,
        candidate,
        signature=signature,
    )
    return evaluate_media_relink_candidate(
        project,
        asset_id=asset.id,
        candidate_target=candidate,
        delivery=delivery,
        expected_scope=scope,
    )


def _dispatch_relink(
    router: WorkspaceCommandRouter,
    confirmation: MediaRelinkConfirmation,
):
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"relink-{confirmation.transaction_id}",
            CommandId.MEDIA_RELINK,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=confirmation,
        )
    )


def test_strict_relink_commits_one_asset_location_and_undo_redo(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "relink.movix")
    imported = _asset("asset-relink", baseline=expected_media_baseline())
    _import(router, imported)

    before = workspace.get_project_session(
        tab_id=router.snapshot().current_target.tab_id,
        session_id=router.snapshot().current_target.session_id,
    ).observe().project.assets[0]
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/moved/asset-relink.mov",
    )
    check = _check(workspace, router, candidate)
    assert check.accepted
    assert not check.no_op
    assert check.reason_codes == ()

    committed = _dispatch_relink(
        router,
        MediaRelinkConfirmation(check, "relink-transaction"),
    )
    assert committed.status is CommandResultStatus.EXECUTED
    assert committed.project_edit_result is not None
    assert committed.project_edit_result.status is ProjectEditStatus.COMMITTED

    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    after = session.observe()
    relinked = after.project.assets[0]
    assert relinked.semantic_media_target == candidate
    assert relinked.id == before.id
    assert relinked.name == before.name
    assert relinked.expected_media_baseline == before.expected_media_baseline
    assert relinked.streams == before.streams
    assert relinked.confirmed_stream_ids == before.confirmed_stream_ids
    assert relinked.metadata == before.metadata
    assert after.state.project_revision == 2
    assert after.editing.history.cursor == 2

    undone = router.dispatch(
        WorkspaceCommandInvocation(
            "relink-undo",
            CommandId.EDIT_UNDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert undone.status is CommandResultStatus.EXECUTED
    assert session.observe().project.assets[0].semantic_media_target == (
        before.semantic_media_target
    )

    redone = router.dispatch(
        WorkspaceCommandInvocation(
            "relink-redo",
            CommandId.EDIT_REDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert redone.status is CommandResultStatus.EXECUTED
    assert session.observe().project.assets[0].semantic_media_target == candidate


def test_relink_router_uses_fresh_affected_clip_ids_for_history_metadata(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project_path = (tmp_path / "relink-impact.movix").resolve()
    context = ProjectDocumentContext(
        MediaPathFlavor.WINDOWS,
        str(project_path).replace("\\", "/"),
    )
    project, asset = project_with_video(
        project_id="project-relink-impact",
        expected_baseline=expected_media_baseline(),
    )
    project_path.write_bytes(
        project_to_bytes(project, target_context=context)
    )
    opened = router.dispatch(
        WorkspaceCommandInvocation(
            "relink-impact-open",
            CommandId.DOCUMENT_OPEN,
            router.snapshot().workspace_revision,
        )
    )
    assert opened.status is CommandResultStatus.DIALOG_REQUIRED
    result = router.continue_pending(
        continuation=opened.continuation,
        payload=OpenWorkspaceProjectRequest(
            project_path,
            opened.origin.captured_workspace_revision,
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED

    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/moved/camera.mov",
    )
    check = _check(workspace, router, candidate)
    assert check.accepted
    assert check.asset_id == asset.id
    assert check.affected_clip_ids == ("video-clip-1",)

    confirmation = MediaRelinkConfirmation(
        replace(check, affected_clip_ids=("stale-clip",)),
        "relink-impact",
    )
    before = router.snapshot().current_target
    assert before is not None
    session = workspace.get_project_session(
        tab_id=before.tab_id,
        session_id=before.session_id,
    )
    before_observation = session.observe()
    committed = _dispatch_relink(router, confirmation)

    assert committed.status is CommandResultStatus.EXECUTED
    assert committed.project_edit_result is not None
    assert committed.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert (
        after.state.project_revision
        == before_observation.state.project_revision + 1
    )
    assert after.state.is_dirty
    assert (
        after.editing.history.cursor
        == before_observation.editing.history.cursor + 1
    )
    assert after.editing.history.entry_count == (
        before_observation.editing.history.entry_count + 1
    )
    assert after.editing.history.next_undo is not None
    assert after.editing.history.next_undo.impact_summary == (
        asset.id,
        "video-clip-1",
    )
    assert after.project.assets[0].semantic_media_target == candidate


def test_relink_same_location_is_a_no_op_without_history_or_redo_change(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "same.movix")
    _import(router, _asset("asset-same", baseline=expected_media_baseline()))
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    before = session.observe()
    candidate = before.project.assets[0].semantic_media_target
    check = _check(workspace, router, candidate)
    assert check.accepted and check.no_op

    result = _dispatch_relink(
        router,
        MediaRelinkConfirmation(check, "relink-no-op"),
    )
    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.NO_OP
    after = session.observe()
    assert after.state.project_revision == before.state.project_revision
    assert after.editing == before.editing
    assert after.project.assets == before.project.assets


def test_relink_without_baseline_preserves_unverified_state(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "unverified.movix")
    _import(router, _asset("asset-unverified", baseline=None))
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/new-unverified.mov",
    )
    check = _check(workspace, router, candidate)
    assert check.accepted
    assert check.comparison is not None
    assert check.comparison.__class__.__name__ == "MediaBaselineUnverified"
    result = _dispatch_relink(
        router,
        MediaRelinkConfirmation(check, "relink-unverified"),
    )
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    target = router.snapshot().current_target
    assert target is not None
    project = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe().project
    assert project.assets[0].expected_media_baseline is None


@pytest.mark.parametrize(
    ("signature_change", "reason"),
    (
        (
            lambda baseline: replace(baseline, file_identity="inode:changed"),
            MediaRelinkReasonCode.BASELINE_CONTENT_IDENTITY_CHANGED,
        ),
        (
            lambda baseline: replace(
                baseline,
                modified_time_ns=baseline.modified_time_ns + 1,
            ),
            MediaRelinkReasonCode.BASELINE_FILE_REVISION_CHANGED,
        ),
        (
            lambda baseline: replace(
                baseline,
                physical_streams=(
                    baseline.physical_streams[0],
                    replace(baseline.physical_streams[0], container_stream_index=1),
                ),
            ),
            MediaRelinkReasonCode.BASELINE_STREAM_SET_CHANGED,
        ),
        (
            lambda baseline: replace(
                baseline,
                physical_streams=(
                    replace(
                        baseline.physical_streams[0],
                        duration=Time.seconds(2),
                    ),
                ),
            ),
            MediaRelinkReasonCode.BASELINE_STREAM_FACT_CHANGED,
        ),
    ),
)
def test_relink_rejects_baseline_identity_revision_stream_and_timing_changes(
    tmp_path: Path,
    signature_change,
    reason: MediaRelinkReasonCode,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / f"reject-{reason.value}.movix")
    _import(router, _asset("asset-reject", baseline=expected_media_baseline()))
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/reject-candidate.mov",
    )
    check = _check(
        workspace,
        router,
        candidate,
        signature=signature_change(expected_media_baseline()),
    )
    assert not check.accepted
    assert reason in check.reason_codes


def test_relink_rejects_global_binding_and_clip_range_mismatch() -> None:
    project, asset = project_with_video(
        project_id="relink-structure",
        expected_baseline=expected_media_baseline(),
    )
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/structure-candidate.mov",
    )
    changed = replace(
        expected_media_baseline(),
        physical_streams=(
            replace(
                expected_media_baseline().physical_streams[0],
                container_stream_index=1,
                duration=Time.seconds(Fraction(1, 2)),
            ),
        ),
    )
    target_scope = MediaObservationScope(
        "tab",
        "session",
        "runtime",
        0,
        project.id,
        0,
        "source",
        0,
    )
    location = MediaLocationObservation(
        candidate.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        candidate.resolved_location_key,
    )
    observation = AssetObservedMedia(asset.id, location, changed)
    delivery = media_delivery(
        asset,
        observation,
        tab_id="tab",
        session_id="session",
        runtime_id="runtime",
        runtime_generation=0,
        project_id=project.id,
        project_revision=0,
        source_context_id="source",
        source_context_revision=0,
        target=candidate,
    )
    check = evaluate_media_relink_candidate(
        project,
        asset_id=asset.id,
        candidate_target=candidate,
        delivery=media_batch((delivery,)),
        expected_scope=target_scope,
    )
    assert not check.accepted
    assert MediaRelinkReasonCode.STREAM_INDEX_MISMATCH in check.reason_codes
    assert MediaRelinkReasonCode.CLIP_RANGE_MISMATCH in check.reason_codes

    format_changed = replace(
        expected_media_baseline(),
        physical_streams=(
            replace(
                expected_media_baseline().physical_streams[0],
                format_stream_id=999,
            ),
        ),
    )
    format_observation = AssetObservedMedia(
        asset.id,
        location,
        format_changed,
    )
    format_delivery = media_delivery(
        asset,
        format_observation,
        tab_id="tab",
        session_id="session",
        runtime_id="runtime",
        runtime_generation=0,
        project_id=project.id,
        project_revision=0,
        source_context_id="source",
        source_context_revision=0,
        target=candidate,
    )
    format_check = evaluate_media_relink_candidate(
        project,
        asset_id=asset.id,
        candidate_target=candidate,
        delivery=media_batch((format_delivery,)),
        expected_scope=target_scope,
    )
    assert not format_check.accepted
    assert MediaRelinkReasonCode.STREAM_FORMAT_ID_MISMATCH in (
        format_check.reason_codes
    )


def test_relink_rejects_old_exact_target_after_project_changes_and_preserves_state(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "stale.movix")
    _import(router, _asset("asset-stale", baseline=expected_media_baseline()))
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/stale-candidate.mov",
    )
    check = _check(workspace, router, candidate)
    confirmation = MediaRelinkConfirmation(check, "relink-stale")
    old_target = router.snapshot().current_target
    assert old_target is not None
    _import(router, _asset("asset-other", baseline=expected_media_baseline()))
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "relink-stale-dispatch",
            CommandId.MEDIA_RELINK,
            router.snapshot().workspace_revision,
            target=old_target,
            payload=confirmation,
        )
    )
    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    current = router.snapshot().current_target
    assert current is not None
    project = workspace.get_project_session(
        tab_id=current.tab_id,
        session_id=current.session_id,
    ).observe().project
    assert tuple(asset.id for asset in project.assets) == (
        "asset-stale",
        "asset-other",
    )


def test_relink_save_as_close_reopen_preserves_candidate_location(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    original_path = tmp_path / "relink-original.movix"
    save_as_path = tmp_path / "relink-save-as.movix"
    _create_project(router, original_path)
    _import(router, _asset("asset-persisted", baseline=expected_media_baseline()))
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/persisted-moved.mov",
    )
    check = _check(workspace, router, candidate)
    assert _dispatch_relink(
        router,
        MediaRelinkConfirmation(check, "relink-persisted"),
    ).project_edit_result.status is ProjectEditStatus.COMMITTED

    target = router.snapshot().current_target
    assert target is not None
    saved = router.dispatch(
        WorkspaceCommandInvocation(
            "relink-save",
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
    save_as_start = router.dispatch(
        WorkspaceCommandInvocation(
            "relink-save-as-start",
            CommandId.DOCUMENT_SAVE_AS,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert save_as_start.status is CommandResultStatus.DIALOG_REQUIRED
    save_as = router.continue_pending(
        continuation=save_as_start.continuation,
        payload=SaveWorkspaceProjectAsRequest(
            target.tab_id,
            target.session_id,
            save_as_path.resolve(),
            False,
            target.expected_tab_revision,
            target.expected_session_revision,
            target.expected_project_revision,
        ),
    )
    assert save_as.status is CommandResultStatus.EXECUTED
    assert save_as_path.exists()
    current = router.snapshot().current_target
    assert current is not None
    session = workspace.get_project_session(
        tab_id=current.tab_id,
        session_id=current.session_id,
    )
    assert session.observe().project.assets[0].semantic_media_target == candidate

    closed = router.dispatch(
        WorkspaceCommandInvocation(
            "relink-close",
            CommandId.DOCUMENT_CLOSE,
            router.snapshot().workspace_revision,
            target=current,
            payload=CloseProjectTabRequest(
                current.tab_id,
                current.session_id,
                router.snapshot().workspace_revision,
                current.expected_tab_revision,
                current.expected_session_revision,
                current.runtime_id,
                current.expected_runtime_revision,
                current.runtime_generation,
            ),
        )
    )
    assert closed.status is CommandResultStatus.EXECUTED
    opened = router.dispatch(
        WorkspaceCommandInvocation(
            "relink-reopen-start",
            CommandId.DOCUMENT_OPEN,
            router.snapshot().workspace_revision,
        )
    )
    assert opened.status is CommandResultStatus.DIALOG_REQUIRED
    reopened = router.continue_pending(
        continuation=opened.continuation,
        payload=OpenWorkspaceProjectRequest(
            save_as_path.resolve(),
            opened.origin.captured_workspace_revision,
        ),
    )
    assert reopened.status is CommandResultStatus.EXECUTED
    current = router.snapshot().current_target
    assert current is not None
    restored = workspace.get_project_session(
        tab_id=current.tab_id,
        session_id=current.session_id,
    ).observe().project
    assert restored.assets[0].semantic_media_target == candidate


def _two_stream_baseline() -> ExpectedMediaBaseline:
    video = expected_media_baseline().physical_streams[0]
    audio = PhysicalStreamSignature(
        1,
        12,
        StreamKind.AUDIO,
        Fraction(1, 48_000),
        Time.zero(),
        Time.zero(),
        Time.seconds(1),
        None,
        None,
        None,
        None,
        None,
        None,
        48_000,
    )
    return replace(
        expected_media_baseline(),
        physical_streams=(video, audio),
    )


def test_composite_clip_relink_reports_unique_affected_clip_ids(
    tmp_path: Path,
) -> None:
    """A composite Clip referencing one Asset twice must dedupe its IDs.

    Both the Video and the Audio Element of one composite Clip point at the
    same Asset, so the per-Element walk reports the Clip ID twice.  The
    accepted relink path must report the distinct referencing Clip set instead
    of tripping the sorted/unique ``affected_clip_ids`` invariant.
    """

    project = make_empty_project(
        name="Composite Relink", project_id="relink-composite"
    )
    asset = project.add_asset(
        asset_id="asset-relink",
        name="Composite Relink Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/asset-relink.mov",
        ),
        expected_media_baseline=_two_stream_baseline(),
        streams=(
            VideoStream(
                id="video-1",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
            AudioStream(
                id="audio-1",
                duration=Time.seconds(1),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 12),
            ),
        ),
        confirmed_stream_ids=("video-1", "audio-1"),
    )
    editor = project.edit_timeline(project.timeline.id)
    track = editor.add_track(
        track_id="media-track",
        name="V1",
        kind=TrackKind.MEDIA,
    )
    insert_av_clip(
        editor,
        video_track_id=track.id,
        asset_id=asset.id,
        video_stream_id="video-1",
        audio_stream_id="audio-1",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(1)),
        video_clip_id="clip-av",
        audio_clip_id="clip-av-audio",
        link_id="link-av",
    )
    project_path = (tmp_path / "composite-relink.movix").resolve()
    project_path.write_bytes(
        project_to_bytes(
            project,
            target_context=ProjectDocumentContext(
                MediaPathFlavor.WINDOWS,
                str(project_path).replace("\\", "/"),
            ),
        )
    )
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    opened = router.dispatch(
        WorkspaceCommandInvocation(
            "relink-composite-open",
            CommandId.DOCUMENT_OPEN,
            router.snapshot().workspace_revision,
        )
    )
    assert opened.status is CommandResultStatus.DIALOG_REQUIRED
    result = router.continue_pending(
        continuation=opened.continuation,
        payload=OpenWorkspaceProjectRequest(
            project_path,
            opened.origin.captured_workspace_revision,
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED

    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/moved/asset-relink.mov",
    )
    check = _check(
        workspace,
        router,
        candidate,
        signature=_two_stream_baseline(),
    )
    assert check.accepted
    assert check.affected_clip_ids == ("clip-av",)

    committed = _dispatch_relink(
        router,
        MediaRelinkConfirmation(check, "relink-composite-tx"),
    )
    assert committed.status is CommandResultStatus.EXECUTED
    assert committed.project_edit_result is not None
    assert committed.project_edit_result.status is ProjectEditStatus.COMMITTED
    target = router.snapshot().current_target
    assert target is not None
    after = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    ).observe()
    assert after.project.assets[0].semantic_media_target == candidate
    assert after.editing.history.entry_count == 1
    assert after.project.timeline.get_clip("clip-av") is not None
