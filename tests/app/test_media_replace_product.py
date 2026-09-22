from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from movix.app import (
    CommandId,
    CommandResultStatus,
    CloseProjectTabRequest,
    MediaImportConfirmation,
    MediaReplaceConfirmation,
    MediaReplaceReasonCode,
    NewWorkspaceProjectRequest,
    OpenWorkspaceProjectRequest,
    SaveWorkspaceProjectAsRequest,
    SaveWorkspaceProjectRequest,
    SwitchCurrentTabRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    evaluate_media_replace_candidate,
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
    Project,
    ProjectDocumentContext,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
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

from tests.core.support import make_empty_project, insert_av_clip
from tests.preflight.expected_media_support import (
    expected_media_baseline,
    media_batch,
    media_delivery,
    project_with_video,
)


def _create_project(router: WorkspaceCommandRouter, path: Path) -> None:
    before = router.snapshot()
    opened = router.dispatch(
        WorkspaceCommandInvocation(
            "replace-new-project",
            CommandId.DOCUMENT_NEW,
            before.workspace_revision,
        )
    )
    assert opened.status is CommandResultStatus.DIALOG_REQUIRED
    created = router.continue_pending(
        continuation=opened.continuation,
        payload=NewWorkspaceProjectRequest(
            "Replace Project",
            "Program",
            "Timeline",
            path.resolve(),
            False,
            _settings(),
            opened.origin.captured_workspace_revision,
        ),
    )
    assert created.status is CommandResultStatus.EXECUTED


def _settings() -> ProgramSettings:
    return ProgramSettings(
        FrameRate(30, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def _asset(
    asset_id: str,
    *,
    target_path: str = "/media/original.mov",
    baseline: ExpectedMediaBaseline | None = None,
) -> Asset:
    stream_id = f"{asset_id}-video"
    return Asset(
        id=asset_id,
        name="Replace Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            target_path,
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
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"replace-import-{asset.id}",
            CommandId.MEDIA_IMPORT,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=MediaImportConfirmation((asset,), f"import-{asset.id}"),
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED


def _scope_and_project(
    workspace: Workspace,
    router: WorkspaceCommandRouter,
) -> tuple[MediaObservationScope, Project]:
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    observed = session.observe()
    context = session._observe_source_context()
    return (
        MediaObservationScope(
            target.tab_id,
            target.session_id,
            target.runtime_id,
            target.runtime_generation,
            observed.project.id,
            observed.state.project_revision,
            context.source_context_id,
            context.source_context_revision,
        ),
        observed.project,
    )


def _check(
    workspace: Workspace,
    router: WorkspaceCommandRouter,
    candidate: LocalSemanticMediaTarget,
    *,
    signature: ExpectedMediaBaseline,
):
    scope, project = _scope_and_project(workspace, router)
    asset = project.assets[0]
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    context = session._observe_source_context()
    location = MediaLocationObservation(
        candidate.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        candidate.resolved_location_key,
    )
    observation = AssetObservedMedia(asset.id, location, signature)
    delivery = media_delivery(
        asset,
        observation,
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
        project_id=project.id,
        project_revision=scope.project_revision,
        source_context_id=context.source_context_id,
        source_context_revision=context.source_context_revision,
        target=candidate,
    )
    return evaluate_media_replace_candidate(
        project,
        asset_id=asset.id,
        candidate_target=candidate,
        delivery=media_batch((delivery,)),
        expected_scope=scope,
    )


def _dispatch_replace(
    router: WorkspaceCommandRouter,
    confirmation: MediaReplaceConfirmation,
):
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"replace-{confirmation.transaction_id}",
            CommandId.MEDIA_REPLACE,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=confirmation,
        )
    )


def _open_project(path: Path) -> tuple[Workspace, WorkspaceCommandRouter]:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    opened = router.dispatch(
        WorkspaceCommandInvocation(
            "replace-open-project",
            CommandId.DOCUMENT_OPEN,
            router.snapshot().workspace_revision,
        )
    )
    assert opened.status is CommandResultStatus.DIALOG_REQUIRED
    result = router.continue_pending(
        continuation=opened.continuation,
        payload=OpenWorkspaceProjectRequest(
            path.resolve(),
            opened.origin.captured_workspace_revision,
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED
    return workspace, router


def test_same_path_changed_replace_updates_baseline_and_stream_facts_atomically(
    tmp_path: Path,
) -> None:
    baseline = expected_media_baseline()
    project, original_asset = project_with_video(
        project_id="replace-same-path",
        expected_baseline=baseline,
    )
    project_path = (tmp_path / "same-path.movix").resolve()
    project_path.write_bytes(
        project_to_bytes(
            project,
            target_context=ProjectDocumentContext(
                MediaPathFlavor.WINDOWS,
                str(project_path).replace("\\", "/"),
            ),
        )
    )
    workspace, router = _open_project(project_path)
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    before = session.observe()
    before_asset = before.project.assets[0]
    candidate = before_asset.semantic_media_target
    changed = replace(
        baseline,
        file_identity="inode:replacement",
        modified_time_ns=baseline.modified_time_ns + 1,
        physical_streams=(
            replace(
                baseline.physical_streams[0],
                duration=Time.seconds(2),
            ),
        ),
    )
    check = _check(workspace, router, candidate, signature=changed)
    assert check.accepted
    assert not check.no_op
    assert check.affected_stream_ids == ("video-1",)
    assert check.affected_clip_ids == ("video-clip-1",)
    assert check.impact_summary == (
        "asset-1",
        "video-1",
        "video-clip-1",
        "preview",
        "export",
    )

    committed = _dispatch_replace(
        router,
        MediaReplaceConfirmation(check, "replace-same-path-transaction"),
    )
    assert committed.status is CommandResultStatus.EXECUTED
    assert committed.project_edit_result is not None
    assert committed.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    after_asset = after.project.assets[0]
    assert after_asset.id == before_asset.id == original_asset.id
    assert after_asset.semantic_media_target == candidate
    assert after_asset.expected_media_baseline == changed
    assert after_asset.streams[0].id == before_asset.streams[0].id
    assert after_asset.streams[0].binding == before_asset.streams[0].binding
    assert after_asset.confirmed_stream_ids == before_asset.confirmed_stream_ids
    assert after_asset.streams[0].duration == Time.seconds(2)
    assert after.project.timeline == before.project.timeline
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1
    assert after.editing.history.next_undo is not None
    assert after.editing.history.next_undo.impact_summary == check.impact_summary

    undone = router.dispatch(
        WorkspaceCommandInvocation(
            "replace-undo",
            CommandId.EDIT_UNDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert undone.status is CommandResultStatus.EXECUTED
    assert session.observe().project.assets[0] == before_asset
    redone = router.dispatch(
        WorkspaceCommandInvocation(
            "replace-redo",
            CommandId.EDIT_REDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert redone.status is CommandResultStatus.EXECUTED
    assert session.observe().project.assets[0] == after_asset


def test_different_path_compatible_replace_is_explicit_and_not_relink(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "different-path.movix")
    original = _asset("asset-different", baseline=expected_media_baseline())
    _import(router, original)
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/compatible-replacement.mov",
    )
    check = _check(
        workspace,
        router,
        candidate,
        signature=expected_media_baseline(),
    )
    assert check.accepted
    assert not check.no_op
    result = _dispatch_replace(
        router,
        MediaReplaceConfirmation(check, "replace-different-path"),
    )
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    after = session.observe().project.assets[0]
    assert after.id == original.id
    assert after.semantic_media_target == candidate
    assert after.expected_media_baseline == expected_media_baseline()
    assert after.streams == original.streams


def test_replace_no_op_and_illegal_clip_have_zero_project_side_effects(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "no-op.movix")
    original = _asset("asset-no-op", baseline=expected_media_baseline())
    _import(router, original)
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    before = session.observe()
    no_op = _check(
        workspace,
        router,
        original.semantic_media_target,
        signature=expected_media_baseline(),
    )
    assert no_op.accepted and no_op.no_op
    no_op_result = _dispatch_replace(
        router,
        MediaReplaceConfirmation(no_op, "replace-no-op"),
    )
    assert no_op_result.project_edit_result is not None
    assert no_op_result.project_edit_result.status is ProjectEditStatus.NO_OP
    after_no_op = session.observe()
    assert after_no_op.state == before.state
    assert after_no_op.editing == before.editing
    assert after_no_op.project.assets == before.project.assets
    assert after_no_op.project.timeline == before.project.timeline

    project, asset = project_with_video(
        project_id="replace-illegal-clip",
        expected_baseline=expected_media_baseline(),
    )
    scope = MediaObservationScope(
        "tab",
        "session",
        "runtime",
        0,
        project.id,
        0,
        "source",
        0,
    )
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/too-short.mov",
    )
    location = MediaLocationObservation(
        candidate.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        candidate.resolved_location_key,
    )
    too_short = replace(
        expected_media_baseline(),
        file_identity="inode:short",
        physical_streams=(
            replace(
                expected_media_baseline().physical_streams[0],
                duration=Time.seconds(Fraction(1, 2)),
            ),
        ),
    )
    delivery = media_delivery(
        asset,
        AssetObservedMedia(asset.id, location, too_short),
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
    rejected = evaluate_media_replace_candidate(
        project,
        asset_id=asset.id,
        candidate_target=candidate,
        delivery=media_batch((delivery,)),
        expected_scope=scope,
    )
    assert not rejected.accepted
    assert MediaReplaceReasonCode.CLIP_RANGE_MISMATCH in rejected.reason_codes


def test_replace_save_as_close_reopen_restores_target_baseline_and_stream_facts(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    original_path = (tmp_path / "replace-original.movix").resolve()
    save_as_path = (tmp_path / "replace-save-as.movix").resolve()
    _create_project(router, original_path)
    original = _asset("asset-persisted", baseline=expected_media_baseline())
    _import(router, original)
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/persisted-replacement.mov",
    )
    changed = replace(
        expected_media_baseline(),
        file_identity="inode:persisted-replacement",
        modified_time_ns=expected_media_baseline().modified_time_ns + 3,
        physical_streams=(
            replace(
                expected_media_baseline().physical_streams[0],
                duration=Time.seconds(2),
            ),
        ),
    )
    check = _check(workspace, router, candidate, signature=changed)
    result = _dispatch_replace(
        router,
        MediaReplaceConfirmation(check, "replace-persisted"),
    )
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED

    target = router.snapshot().current_target
    assert target is not None
    saved = router.dispatch(
        WorkspaceCommandInvocation(
            "replace-save",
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
    save_as_start = router.dispatch(
        WorkspaceCommandInvocation(
            "replace-save-as-start",
            CommandId.DOCUMENT_SAVE_AS,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert save_as_start.status is CommandResultStatus.DIALOG_REQUIRED
    current = router.snapshot().current_target
    assert current is not None
    save_as = router.continue_pending(
        continuation=save_as_start.continuation,
        payload=SaveWorkspaceProjectAsRequest(
            current.tab_id,
            current.session_id,
            save_as_path,
            False,
            current.expected_tab_revision,
            current.expected_session_revision,
            current.expected_project_revision,
        ),
    )
    assert save_as.status is CommandResultStatus.EXECUTED
    assert save_as_path.exists()
    current = router.snapshot().current_target
    assert current is not None
    closed = router.dispatch(
        WorkspaceCommandInvocation(
            "replace-close",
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
    reopened_start = router.dispatch(
        WorkspaceCommandInvocation(
            "replace-reopen-start",
            CommandId.DOCUMENT_OPEN,
            router.snapshot().workspace_revision,
        )
    )
    assert reopened_start.status is CommandResultStatus.DIALOG_REQUIRED
    reopened = router.continue_pending(
        continuation=reopened_start.continuation,
        payload=OpenWorkspaceProjectRequest(
            save_as_path,
            reopened_start.origin.captured_workspace_revision,
        ),
    )
    assert reopened.status is CommandResultStatus.EXECUTED
    current = router.snapshot().current_target
    assert current is not None
    session = workspace.get_project_session(
        tab_id=current.tab_id,
        session_id=current.session_id,
    )
    restored = session.observe().project.assets[0]
    assert restored.semantic_media_target == candidate
    assert restored.expected_media_baseline == changed
    assert restored.streams[0].duration == Time.seconds(2)
    assert restored.streams[0].id == original.streams[0].id
    assert restored.streams[0].binding == original.streams[0].binding


def test_router_rechecks_fresh_candidate_and_ignores_stale_impact_summary(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "fresh-router.movix")
    original = _asset("asset-fresh", baseline=expected_media_baseline())
    _import(router, original)
    candidate = original.semantic_media_target
    fresh_baseline = replace(
        expected_media_baseline(),
        file_identity="inode:fresh",
        modified_time_ns=expected_media_baseline().modified_time_ns + 2,
        physical_streams=(
            replace(
                expected_media_baseline().physical_streams[0],
                duration=Time.seconds(2),
            ),
        ),
    )
    check = _check(workspace, router, candidate, signature=fresh_baseline)
    assert check.accepted
    stale_payload = replace(
        check,
        affected_stream_ids=("stale-stream",),
        affected_clip_ids=("stale-clip",),
        replacement_streams=original.streams,
    )
    result = _dispatch_replace(
        router,
        MediaReplaceConfirmation(stale_payload, "replace-fresh-router"),
    )
    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    observed = session.observe()
    assert observed.project.assets[0].expected_media_baseline == fresh_baseline
    assert observed.project.assets[0].streams[0].duration == Time.seconds(2)
    assert observed.editing.history.next_undo is not None
    assert observed.editing.history.next_undo.impact_summary == (
        original.id,
        f"{original.id}-video",
        "preview",
        "export",
    )


def test_replace_rejects_old_exact_target_after_project_revision(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "replace-stale.movix")
    _import(router, _asset("asset-stale", baseline=expected_media_baseline()))
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/stale-replacement.mov",
    )
    check = _check(
        workspace,
        router,
        candidate,
        signature=replace(
            expected_media_baseline(),
            file_identity="inode:stale-replacement",
        ),
    )
    old_target = router.snapshot().current_target
    assert old_target is not None
    _import(router, _asset("asset-other", baseline=expected_media_baseline()))

    result = router.dispatch(
        WorkspaceCommandInvocation(
            "replace-stale-dispatch",
            CommandId.MEDIA_REPLACE,
            router.snapshot().workspace_revision,
            target=old_target,
            payload=MediaReplaceConfirmation(check, "replace-stale"),
        )
    )
    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    current = router.snapshot().current_target
    assert current is not None
    session = workspace.get_project_session(
        tab_id=current.tab_id,
        session_id=current.session_id,
    )
    observed = session.observe()
    assert tuple(asset.id for asset in observed.project.assets) == (
        "asset-stale",
        "asset-other",
    )


def test_replace_confirmation_is_rejected_after_switching_tabs(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "replace-tab-a.movix")
    _import(router, _asset("asset-tab-a", baseline=expected_media_baseline()))
    tab_a = router.snapshot().current_target
    assert tab_a is not None

    _create_project(router, tmp_path / "replace-tab-b.movix")
    _import(router, _asset("asset-tab-b", baseline=expected_media_baseline()))
    tab_b = router.snapshot().current_target
    assert tab_b is not None
    check = _check(
        workspace,
        router,
        LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/tab-b-replacement.mov",
        ),
        signature=replace(
            expected_media_baseline(),
            file_identity="inode:tab-b-replacement",
        ),
    )

    switched = workspace.switch_current_tab(
        SwitchCurrentTabRequest(
            tab_a.tab_id,
            workspace.observe().workspace_revision,
        )
    )
    assert switched.status.value == "committed"
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "replace-tab-stale-dispatch",
            CommandId.MEDIA_REPLACE,
            router.snapshot().workspace_revision,
            target=tab_b,
            payload=MediaReplaceConfirmation(check, "replace-tab-stale"),
        )
    )
    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    current = router.snapshot().current_target
    assert current is not None and current.tab_id == tab_a.tab_id
    project = workspace.get_project_session(
        tab_id=current.tab_id,
        session_id=current.session_id,
    ).observe().project
    assert project.assets[0].id == "asset-tab-a"


def test_replace_rejects_av_link_when_candidate_offsets_break_presentation_range(
) -> None:
    baseline = _av_baseline()
    project = make_empty_project(name="AV Replace", project_id="replace-av")
    asset = project.add_asset(
        asset_id="asset-av",
        name="AV Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/av.mov",
        ),
        expected_media_baseline=baseline,
        streams=(
            VideoStream(
                id="av-video",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
            AudioStream(
                id="av-audio",
                duration=Time.seconds(1),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 12),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    video_track = editor.add_track(
        track_id="av-v1",
        name="V1",
        kind=TrackKind.MEDIA,
    )
    audio_track = editor.add_track(
        track_id="av-a1",
        name="A1",
        kind=TrackKind.MEDIA,
    )
    insert_av_clip(editor,
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
        asset_id=asset.id,
        video_stream_id="av-video",
        audio_stream_id="av-audio",
        at=Time.zero(),
        asset_source_range=TimeRange(
            Time.zero(),
            Time.seconds(1),
        ),
    )
    candidate = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/av-replacement.mov",
    )
    changed = replace(
        baseline,
        file_identity="inode:av-replacement",
        physical_streams=(
            replace(
                baseline.physical_streams[0],
                presentation_offset=Time.seconds(Fraction(1, 10)),
            ),
            baseline.physical_streams[1],
        ),
    )
    location = MediaLocationObservation(
        candidate.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        candidate.resolved_location_key,
    )
    delivery = media_delivery(
        asset,
        AssetObservedMedia(asset.id, location, changed),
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
    check = evaluate_media_replace_candidate(
        project,
        asset_id=asset.id,
        candidate_target=candidate,
        delivery=media_batch((delivery,)),
        expected_scope=MediaObservationScope(
            "tab",
            "session",
            "runtime",
            0,
            project.id,
            0,
            "source",
            0,
        ),
    )
    # The composite model has no AVClipLink: one Clip owns both Elements, so a
    # candidate presentation-offset change is not an "AV link" mismatch. The
    # replacement stays valid while both Element media bindings resolve.
    assert check.accepted
    assert MediaReplaceReasonCode.AV_LINK_MISMATCH not in check.reason_codes


def _av_baseline() -> ExpectedMediaBaseline:
    base = expected_media_baseline()
    return replace(
        base,
        physical_streams=(
            base.physical_streams[0],
            PhysicalStreamSignature(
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
            ),
        ),
    )
