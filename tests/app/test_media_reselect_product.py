from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from movix.app import (
    CommandId,
    CommandResultStatus,
    CloseProjectTabRequest,
    MediaImportConfirmation,
    MediaStreamReselectConfirmation,
    MediaStreamReselectReasonCode,
    MediaStreamSelection,
    NewWorkspaceProjectRequest,
    OpenWorkspaceProjectRequest,
    SaveWorkspaceProjectRequest,
    SaveWorkspaceProjectAsRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    evaluate_media_stream_reselect_candidate,
)
from movix.core import (
    Asset,
    AudioStream,
    ExpectedMediaBaseline,
    FrameRate,
    MediaPathFlavor,
    PhysicalStreamSignature,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    ProjectDocumentContext,
)
from movix.core._project_codec import project_to_bytes
from movix.editing import ProjectEditStatus
from movix.media import (
    AssetObservedMedia,
    MediaBaselineChanged,
    MediaLocationObservation,
    MediaObservationScope,
    MediaUriKind,
)

from tests.core.support import (
    insert_av_clip,
    insert_media_clip,
    local_media_target,
    make_empty_project,
)
from tests.preflight.expected_media_support import (
    expected_media_baseline,
    media_batch,
    media_delivery,
)


def _settings() -> ProgramSettings:
    return ProgramSettings(
        FrameRate(30, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def _two_stream_baseline() -> ExpectedMediaBaseline:
    baseline = expected_media_baseline()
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
        baseline,
        physical_streams=(baseline.physical_streams[0], audio),
    )


_DEFAULT_EXPECTED_BASELINE = object()


def _asset(
    *,
    confirmed: tuple[str, ...] = ("video-1", "audio-1"),
    expected_baseline: ExpectedMediaBaseline | None | object = (
        _DEFAULT_EXPECTED_BASELINE
    ),
):
    baseline = (
        _two_stream_baseline()
        if expected_baseline is _DEFAULT_EXPECTED_BASELINE
        else expected_baseline
    )
    return Asset(
        id="asset-reselect",
        name="Reselect Camera",
        semantic_media_target=local_media_target("media/reselect.mov"),
        expected_media_baseline=baseline,
        streams=(
            VideoStream(
                id="video-1",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=None,
            ),
            AudioStream(
                id="audio-1",
                duration=Time.seconds(1),
                sample_rate=48_000,
                binding=None,
            ),
        ),
        confirmed_stream_ids=confirmed,
    )


def _create_project(router: WorkspaceCommandRouter, path: Path) -> None:
    before = router.snapshot()
    created = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-new-project",
            CommandId.DOCUMENT_NEW,
            before.workspace_revision,
        )
    )
    assert created.status is CommandResultStatus.DIALOG_REQUIRED
    result = router.continue_pending(
        continuation=created.continuation,
        payload=NewWorkspaceProjectRequest(
            "Reselect Project",
            "Program",
            "Timeline",
            path.resolve(),
            False,
            _settings(),
            created.origin.captured_workspace_revision,
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED


def _import(router: WorkspaceCommandRouter, asset) -> None:
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-import",
            CommandId.MEDIA_IMPORT,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=MediaImportConfirmation((asset,), "reselect-import-tx"),
        )
    )
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED


def _open_project(path: Path) -> tuple[Workspace, WorkspaceCommandRouter]:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    start = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-open",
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


def _scope_and_project(
    workspace: Workspace,
    router: WorkspaceCommandRouter,
) -> tuple[MediaObservationScope, object]:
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
    *,
    confirmed: tuple[str, ...],
    selections: tuple[MediaStreamSelection, ...] | None = None,
    signature: ExpectedMediaBaseline | None = None,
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
    baseline = _two_stream_baseline() if signature is None else signature
    observation = AssetObservedMedia(
        asset.id,
        MediaLocationObservation(
            asset.semantic_media_target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            asset.semantic_media_target.resolved_location_key,
        ),
        baseline,
    )
    member = media_delivery(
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
    )
    if selections is None:
        selections = (
            MediaStreamSelection("video-1", 0),
            MediaStreamSelection("audio-1", 1),
        )
    return evaluate_media_stream_reselect_candidate(
        project,
        asset_id=asset.id,
        stream_selections=selections,
        confirmed_stream_ids=confirmed,
        delivery=media_batch((member,)),
        expected_scope=scope,
    )


def _dispatch(router: WorkspaceCommandRouter, confirmation) -> object:
    snapshot = router.snapshot()
    assert snapshot.current_target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"reselect-dispatch-{confirmation.transaction_id}",
            CommandId.MEDIA_RESELECT_STREAMS,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=confirmation,
        )
    )


def test_unreferenced_reselect_requires_explicit_mapping_and_allows_no_audio(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "unreferenced.movix")
    _import(router, _asset(confirmed=("video-1",)))

    incomplete = _check(
        workspace,
        router,
        confirmed=("video-1",),
        selections=(),
    )
    assert not incomplete.accepted
    assert MediaStreamReselectReasonCode.STREAM_SELECTION_REQUIRED in (
        incomplete.reason_codes
    )

    duplicate = _check(
        workspace,
        router,
        confirmed=("video-1",),
        selections=(
            MediaStreamSelection("video-1", 0),
            MediaStreamSelection("audio-1", 0),
        ),
    )
    assert not duplicate.accepted
    assert MediaStreamReselectReasonCode.STREAM_SELECTION_DUPLICATE in (
        duplicate.reason_codes
    )

    wrong_kind = _check(
        workspace,
        router,
        confirmed=("video-1",),
        selections=(
            MediaStreamSelection("video-1", 1),
            MediaStreamSelection("audio-1", 0),
        ),
    )
    assert not wrong_kind.accepted
    assert MediaStreamReselectReasonCode.STREAM_KIND_MISMATCH in (
        wrong_kind.reason_codes
    )

    complete = _dispatch(
        router,
        MediaStreamReselectConfirmation(
            _check(workspace, router, confirmed=("video-1",)),
            "reselect-unreferenced-tx",
        ),
    )
    assert complete.project_edit_result is not None
    assert complete.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = workspace.get_project_session(
        tab_id=router.snapshot().current_target.tab_id,
        session_id=router.snapshot().current_target.session_id,
    ).observe()
    asset = after.project.assets[0]
    assert asset.confirmed_stream_ids == ("video-1",)
    assert asset.streams[0].binding is not None
    assert asset.streams[1].binding is not None
    assert after.editing.history.entry_count == 2
    assert after.state.project_revision == 2


def test_changed_reselect_rejects_forged_confirmation_atomically(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "changed-reselect.movix")
    _import(router, _asset())
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    before = session.observe()
    original_baseline = before.project.assets[0].expected_media_baseline
    assert original_baseline is not None
    changed_signature = replace(
        original_baseline,
        size_bytes=original_baseline.size_bytes + 1,
    )

    changed = _check(
        workspace,
        router,
        confirmed=("video-1", "audio-1"),
        signature=changed_signature,
    )
    assert isinstance(changed.comparison, MediaBaselineChanged)
    assert not changed.accepted
    assert MediaStreamReselectReasonCode.BASELINE_CHANGED in (
        changed.reason_codes
    )
    assert changed.updated_expected_media_baseline is None

    valid = _check(
        workspace,
        router,
        confirmed=("video-1", "audio-1"),
    )
    assert valid.accepted
    forged = replace(
        changed,
        accepted=True,
        no_op=False,
        reselected_streams=valid.reselected_streams,
        updated_expected_media_baseline=changed_signature,
        reason_codes=(),
        affected_stream_ids=valid.affected_stream_ids,
        affected_clip_ids=valid.affected_clip_ids,
    )
    result = _dispatch(
        router,
        MediaStreamReselectConfirmation(forged, "changed-reselect-forged-tx"),
    )
    assert result.status is CommandResultStatus.REJECTED

    after = session.observe()
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.state == before.state
    assert after.editing == before.editing
    assert after.state.is_dirty == before.state.is_dirty
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history.entry_count == before.editing.history.entry_count
    before_asset = before.project.assets[0]
    after_asset = after.project.assets[0]
    assert after_asset.id == before_asset.id
    assert after_asset.expected_media_baseline == original_baseline
    assert after_asset.confirmed_stream_ids == before_asset.confirmed_stream_ids
    assert tuple(stream.binding for stream in after_asset.streams) == tuple(
        stream.binding for stream in before_asset.streams
    )


def test_reselect_preserves_original_baseline_including_none(
    tmp_path: Path,
) -> None:
    original_baseline = _two_stream_baseline()
    for index, expected_baseline in enumerate((original_baseline, None)):
        workspace = Workspace()
        router = WorkspaceCommandRouter(workspace)
        _create_project(
            router,
            tmp_path / f"preserve-baseline-{index}.movix",
        )
        _import(
            router,
            _asset(expected_baseline=expected_baseline),
        )
        result = _dispatch(
            router,
            MediaStreamReselectConfirmation(
                _check(
                    workspace,
                    router,
                    confirmed=("video-1", "audio-1"),
                    signature=(
                        _two_stream_baseline()
                        if expected_baseline is None
                        else expected_baseline
                    ),
                ),
                f"preserve-baseline-{index}-tx",
            ),
        )
        assert result.project_edit_result is not None
        assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
        target = router.snapshot().current_target
        assert target is not None
        observed = workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        ).observe()
        assert observed.project.assets[0].expected_media_baseline == (
            expected_baseline
        )


def test_router_recomputes_fresh_evidence_and_ignores_forged_summary(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "fresh-evidence.movix")
    _import(router, _asset())
    check = _check(workspace, router, confirmed=("video-1", "audio-1"))
    assert check.accepted
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    before_commit = session.observe()
    forged = replace(
        check,
        no_op=True,
        affected_stream_ids=("forged-stream",),
    )
    result = _dispatch(
        router,
        MediaStreamReselectConfirmation(forged, "reselect-fresh-tx"),
    )
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    after_commit = session.observe()
    history = after_commit.editing.history
    assert history.next_undo is not None
    assert "forged-stream" not in history.next_undo.impact_summary
    assert "asset-reselect" in history.next_undo.impact_summary

    stale = _dispatch(
        router,
        MediaStreamReselectConfirmation(check, "reselect-stale-tx"),
    )
    assert stale.status is CommandResultStatus.REJECTED
    after_stale = session.observe()
    assert after_stale.semantic_snapshot == after_commit.semantic_snapshot
    assert after_stale.state == after_commit.state
    assert after_stale.editing == after_commit.editing

    no_op_check = _check(
        workspace,
        router,
        confirmed=("video-1", "audio-1"),
    )
    assert no_op_check.accepted
    assert no_op_check.no_op
    no_op = _dispatch(
        router,
        MediaStreamReselectConfirmation(no_op_check, "reselect-noop-tx"),
    )
    assert no_op.project_edit_result is not None
    assert no_op.project_edit_result.status is ProjectEditStatus.NO_OP
    after_no_op = session.observe()
    assert after_no_op.semantic_snapshot == after_commit.semantic_snapshot
    assert after_no_op.state == after_commit.state
    assert after_no_op.editing == after_commit.editing

    undone = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-undo",
            CommandId.EDIT_UNDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert undone.project_edit_result is not None
    assert undone.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.assets[0] == before_commit.project.assets[0]

    redone = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-redo",
            CommandId.EDIT_REDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert redone.project_edit_result is not None
    assert redone.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.assets[0] == after_commit.project.assets[0]


def test_reselect_confirmation_isolated_from_another_tab(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _create_project(router, tmp_path / "first.movix")
    _import(router, _asset())
    first_target = router.snapshot().current_target
    assert first_target is not None
    first_session = workspace.get_project_session(
        tab_id=first_target.tab_id,
        session_id=first_target.session_id,
    )
    first_check = _check(
        workspace,
        router,
        confirmed=("video-1", "audio-1"),
    )
    first_before = first_session.observe()

    _create_project(router, tmp_path / "second.movix")
    _import(router, _asset())
    second_target = router.snapshot().current_target
    assert second_target is not None
    second_session = workspace.get_project_session(
        tab_id=second_target.tab_id,
        session_id=second_target.session_id,
    )
    second_before = second_session.observe()

    result = _dispatch(
        router,
        MediaStreamReselectConfirmation(first_check, "reselect-cross-tab-tx"),
    )
    assert result.status is CommandResultStatus.REJECTED
    first_after = first_session.observe()
    second_after = second_session.observe()
    assert first_after.semantic_snapshot == first_before.semantic_snapshot
    assert first_after.state == first_before.state
    assert first_after.editing == first_before.editing
    assert second_after.semantic_snapshot == second_before.semantic_snapshot
    assert second_after.state == second_before.state
    assert second_after.editing == second_before.editing


def test_referenced_reselect_rejects_partial_confirmed_set_atomically(
    tmp_path: Path,
) -> None:
    project = make_empty_project(
        name="Referenced", project_id="reselect-ref"
    )
    asset = project.add_asset(
        asset_id="asset-reselect",
        name="Referenced Camera",
        semantic_media_target=local_media_target("media/reselect.mov"),
        expected_media_baseline=_two_stream_baseline(),
        streams=(
            VideoStream(
                id="video-1",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=None,
            ),
            AudioStream(
                id="audio-1",
                duration=Time.seconds(1),
                sample_rate=48_000,
                binding=None,
            ),
        ),
        confirmed_stream_ids=("video-1", "audio-1"),
    )
    editor = project.edit_timeline(project.timeline.id)
    video_track = editor.add_track(
        track_id="video-track",
        name="Video",
        kind=TrackKind.MEDIA,
    )
    audio_track = editor.add_track(
        track_id="audio-track",
        name="Audio",
        kind=TrackKind.MEDIA,
    )
    insert_media_clip(
        editor,
        project,
        track_id=video_track.id,
        clip_id="video-clip",
        asset_id=asset.id,
        stream_id="video-1",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    insert_media_clip(
        editor,
        project,
        track_id=audio_track.id,
        clip_id="audio-clip",
        asset_id=asset.id,
        stream_id="audio-1",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    project_path = (tmp_path / "referenced.movix").resolve()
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
    before = _scope_and_project(workspace, router)[1]
    rejected = _check(workspace, router, confirmed=("video-1",))
    assert not rejected.accepted
    assert MediaStreamReselectReasonCode.CONFIRMED_STREAM_REFERENCED in (
        rejected.reason_codes
    )
    assert _scope_and_project(workspace, router)[1].timeline == before.timeline

    short_video = replace(
        _two_stream_baseline().physical_streams[0],
        duration=Time.seconds(Fraction(1, 2)),
    )
    range_rejected = _check(
        workspace,
        router,
        confirmed=("video-1", "audio-1"),
        signature=replace(
            _two_stream_baseline(),
            physical_streams=(
                short_video,
                _two_stream_baseline().physical_streams[1],
            ),
        ),
    )
    assert not range_rejected.accepted
    assert MediaStreamReselectReasonCode.CLIP_RANGE_MISMATCH in (
        range_rejected.reason_codes
    )
    assert _scope_and_project(workspace, router)[1].timeline == before.timeline

    accepted = _check(
        workspace,
        router,
        confirmed=("video-1", "audio-1"),
    )
    assert accepted.accepted
    result = _dispatch(
        router,
        MediaStreamReselectConfirmation(accepted, "reselect-referenced-tx"),
    )
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    after_observation = workspace.get_project_session(
        tab_id=router.snapshot().current_target.tab_id,
        session_id=router.snapshot().current_target.session_id,
    ).observe()
    after = after_observation.project
    assert after.timeline == before.timeline
    assert after.assets[0].id == before.assets[0].id
    assert after_observation.state.project_revision == 1


def test_reselect_save_close_reopen_restores_binding_and_confirmation(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project_path = (tmp_path / "persisted.movix").resolve()
    _create_project(router, project_path)
    _import(router, _asset(confirmed=("video-1",)))
    result = _dispatch(
        router,
        MediaStreamReselectConfirmation(
            _check(workspace, router, confirmed=("video-1", "audio-1")),
            "reselect-persisted-tx",
        ),
    )
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    target = router.snapshot().current_target
    assert target is not None
    saved = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-save",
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
    save_as_path = (tmp_path / "reselect-save-as.movix").resolve()
    target = router.snapshot().current_target
    assert target is not None
    save_as_start = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-save-as-start",
            CommandId.DOCUMENT_SAVE_AS,
            router.snapshot().workspace_revision,
            target=target,
        )
    )
    assert save_as_start.status is CommandResultStatus.DIALOG_REQUIRED
    target = router.snapshot().current_target
    assert target is not None
    saved_as = router.continue_pending(
        continuation=save_as_start.continuation,
        payload=SaveWorkspaceProjectAsRequest(
            target.tab_id,
            target.session_id,
            save_as_path,
            False,
            target.expected_tab_revision,
            target.expected_session_revision,
            target.expected_project_revision,
        ),
    )
    assert saved_as.status is CommandResultStatus.EXECUTED
    assert save_as_path.exists()
    target = router.snapshot().current_target
    assert target is not None
    closed = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-close",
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
    reopened_workspace, reopened_router = _open_project(save_as_path)
    reopened_target = reopened_router.snapshot().current_target
    assert reopened_target is not None
    reopened = reopened_workspace.get_project_session(
        tab_id=reopened_target.tab_id,
        session_id=reopened_target.session_id,
    ).observe()
    assert reopened.project.assets[0].confirmed_stream_ids == (
        "video-1",
        "audio-1",
    )
    reopened_asset = reopened.project.assets[0]
    assert reopened_asset.expected_media_baseline == _two_stream_baseline()
    assert all(stream.binding is not None for stream in reopened_asset.streams)
    assert tuple(
        stream.binding.container_stream_index
        for stream in reopened_asset.streams
        if stream.binding is not None
    ) == (0, 1)
    assert reopened.editing.history.entry_count == 0


def test_composite_clip_reselect_reports_unique_affected_clip_ids(
    tmp_path: Path,
) -> None:
    """One composite Clip twice referencing the Asset must not duplicate IDs.

    A composite Clip owns both a Video and an Audio Element bound to the same
    Asset, so a naive per-Element walk reports the Clip ID twice and the
    accepted check fails its sorted/unique invariant.  The accepted Stream
    Reselect path must instead report the distinct referencing Clip set.
    """

    project = make_empty_project(
        name="Composite Reselect", project_id="reselect-composite"
    )
    asset = project.add_asset(
        asset_id="asset-reselect",
        name="Composite Camera",
        semantic_media_target=local_media_target("media/reselect.mov"),
        expected_media_baseline=_two_stream_baseline(),
        streams=(
            VideoStream(
                id="video-1",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=None,
            ),
            AudioStream(
                id="audio-1",
                duration=Time.seconds(1),
                sample_rate=48_000,
                binding=None,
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
    project_path = (tmp_path / "composite-reselect.movix").resolve()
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
    before = _scope_and_project(workspace, router)[1]

    check = _check(workspace, router, confirmed=("video-1", "audio-1"))
    assert check.accepted
    assert check.no_op is False
    assert check.affected_clip_ids == ("clip-av",)
    assert check.affected_stream_ids == ("video-1", "audio-1")

    result = _dispatch(
        router,
        MediaStreamReselectConfirmation(check, "reselect-composite-tx"),
    )
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    committed = session.observe()
    assert committed.project.timeline == before.timeline
    assert committed.state.project_revision == 1
    assert committed.editing.history.entry_count == 1
    committed_asset = committed.project.assets[0]
    assert committed_asset.confirmed_stream_ids == ("video-1", "audio-1")
    assert tuple(
        stream.binding.container_stream_index
        for stream in committed_asset.streams
        if stream.binding is not None
    ) == (0, 1)
    committed_clip = committed.project.timeline.get_clip("clip-av")
    assert tuple(element.stream_id for element in committed_clip.elements) == (
        "video-1",
        "audio-1",
    )

    undone = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-composite-undo",
            CommandId.EDIT_UNDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert undone.project_edit_result is not None
    assert undone.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.assets[0] == before.assets[0]

    redone = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-composite-redo",
            CommandId.EDIT_REDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert redone.project_edit_result is not None
    assert redone.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.assets[0] == committed_asset

    target = router.snapshot().current_target
    assert target is not None
    saved = router.dispatch(
        WorkspaceCommandInvocation(
            "reselect-composite-save",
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

    reopened_workspace, reopened_router = _open_project(project_path)
    reopened_target = reopened_router.snapshot().current_target
    assert reopened_target is not None
    reopened = reopened_workspace.get_project_session(
        tab_id=reopened_target.tab_id,
        session_id=reopened_target.session_id,
    ).observe()
    reopened_asset = reopened.project.assets[0]
    assert reopened_asset.confirmed_stream_ids == ("video-1", "audio-1")
    assert reopened_asset.expected_media_baseline == _two_stream_baseline()
    assert tuple(
        stream.binding.container_stream_index
        for stream in reopened_asset.streams
        if stream.binding is not None
    ) == (0, 1)
    reopened_clip = reopened.project.timeline.get_clip("clip-av")
    assert tuple(element.stream_id for element in reopened_clip.elements) == (
        "video-1",
        "audio-1",
    )
    assert reopened.editing.history.entry_count == 0
