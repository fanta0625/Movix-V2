from __future__ import annotations

from dataclasses import FrozenInstanceError, fields, replace
import inspect
from pathlib import Path

import pytest

import movix.app._expected_media_recovery as recovery
import movix.app.project_session as session_module
import movix.media._expected_media_observation as media_observation
from movix.core import (
    Asset,
    ContainerStreamBinding,
    ConformPolicy,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    OpaqueLegacyMediaTarget,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.editing.project_edits import ProjectEditRequest, ReplaceProgramSettingsEdit
from movix.editing.project_result import ProjectEditStatus
from movix.media import (
    AssetObservedMedia,
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    MediaLocationObservation,
    MediaObservationOutcome,
    MediaObservationReason,
    MediaUriKind,
)

from tests.app.test_project_session_foundation import make_project, settings, stage_session
from tests.editing.test_expected_media_asset_change import baseline


def target(path: str) -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(MediaPathFlavor.POSIX, path)


def bound_stream(*, stream_id: str = "video-0") -> VideoStream:
    signature = baseline().physical_streams[0]
    return VideoStream(
        id=stream_id,
        duration=signature.duration,
        frame_rate=signature.frame_rate,
        presentation_offset=signature.presentation_offset,
        frame_rate_mode=signature.frame_rate_mode,
        display_transform=signature.display_transform,
        binding=ContainerStreamBinding(
            signature.container_stream_index,
            signature.kind,
            signature.format_stream_id,
        ),
    )


def asset(
    *,
    asset_id: str = "asset-1",
    media_target: LocalSemanticMediaTarget | OpaqueLegacyMediaTarget | None = None,
    expected=None,
    stream_id: str = "video-0",
    name: str = "Camera",
) -> Asset:
    return Asset(
        id=asset_id,
        name=name,
        semantic_media_target=(
            target("/project/media/camera.mov")
            if media_target is None
            else media_target
        ),
        expected_media_baseline=expected,
        streams=(bound_stream(stream_id=stream_id),),
        metadata={"movix.asset": {"name": name}},
    )


def observed(value: Asset, *, signature=None) -> AssetObservedMedia:
    target_value = value.semantic_media_target
    assert isinstance(target_value, LocalSemanticMediaTarget)
    location = MediaLocationObservation(
        requested_uri=target_value.normalized_absolute_path,
        uri_kind=MediaUriKind.ABSOLUTE_LOCAL,
        resolved_location_key=target_value.resolved_location_key,
    )
    return AssetObservedMedia(
        value.id,
        location,
        baseline() if signature is None else signature,
    )


def correlation(session, value: Asset, observation):
    return recovery._capture_expected_media_recovery_correlation(
        session,
        asset_id=value.id,
        target=value.semantic_media_target,
        observation=observation,
    )


def add_asset(project, value: Asset):
    project.add_asset(
        asset_id=value.id,
        name=value.name,
        semantic_media_target=value.semantic_media_target,
        expected_media_baseline=value.expected_media_baseline,
        streams=value.streams,
        metadata=value.metadata,
    )
    return project


def session_with(value: Asset):
    return stage_session(
        suffix=f"recovery-{value.id}",
        project=add_asset(make_project(), value),
    )[1]


def import_request(session, candidate: Asset, observation, **kwargs):
    return recovery.ExpectedMediaImportRequest(
        correlation(session, candidate, observation),
        candidate,
        observation,
        **kwargs,
    )


def replace_request(session, current_id: str, candidate: Asset, observation, **kwargs):
    return recovery.ExpectedMediaReplaceRequest(
        correlation(session, candidate, observation),
        current_id,
        candidate,
        observation,
        **kwargs,
    )


def accept_request(session, current: Asset, observation, **kwargs):
    return recovery.ExpectedMediaAcceptCurrentRequest(
        correlation(session, current, observation),
        current.id,
        observation,
        **kwargs,
    )


def relink_request(session, current_id: str, candidate: Asset, observation, **kwargs):
    return recovery.ExpectedMediaRelinkRequest(
        correlation(session, candidate, observation),
        current_id,
        candidate,
        observation,
        **kwargs,
    )


def test_four_operations_commit_complete_atomic_states() -> None:
    _, import_session = stage_session(suffix="recovery-import-r1")
    imported = asset(asset_id="imported", expected=baseline())
    import_result = recovery.import_expected_media_asset(
        import_session,
        import_request(
            import_session,
            imported,
            observed(imported),
            transaction_id="recovery-import-r1",
        ),
    )
    assert isinstance(import_result, recovery.ExpectedMediaCommitted)
    assert import_result.status is recovery.ExpectedMediaMutationStatus.COMMITTED
    assert import_result.entry_id is not None
    assert import_session.observe().editing.history.entry_count == 1
    assert import_session.observe().state.project_revision == 1

    current = asset(expected=baseline())
    replace_session = session_with(current)
    replacement = asset(
        media_target=target("/project/media/replacement.mov"),
        expected=baseline(),
    )
    replace_result = recovery.replace_expected_media_asset(
        replace_session,
        replace_request(
            replace_session,
            current.id,
            replacement,
            observed(replacement),
            transaction_id="recovery-replace-r1",
        ),
    )
    assert isinstance(replace_result, recovery.ExpectedMediaCommitted)
    assert replace_session.observe().project.get_asset(current.id) == replacement
    assert replace_session.observe().editing.history.entry_count == 1

    unverified = asset(expected=None)
    accept_session = session_with(unverified)
    accept_result = recovery.accept_current_media(
        accept_session,
        accept_request(
            accept_session,
            unverified,
            observed(unverified),
            transaction_id="recovery-accept-r1",
        ),
    )
    assert isinstance(accept_result, recovery.ExpectedMediaCommitted)
    assert accept_session.observe().project.get_asset(unverified.id).expected_media_baseline == baseline()
    assert accept_session.observe().editing.history.entry_count == 1

    relink_session = session_with(current)
    relinked = asset(
        media_target=target("/project/media/relinked.mov"),
        expected=None,
    )
    relink_result = recovery.relink_expected_media_asset(
        relink_session,
        relink_request(
            relink_session,
            current.id,
            relinked,
            observed(relinked),
            transaction_id="recovery-relink-r1",
        ),
    )
    assert isinstance(relink_result, recovery.ExpectedMediaCommitted)
    after_relink = relink_session.observe().project.get_asset(current.id)
    assert after_relink.semantic_media_target == relinked.semantic_media_target
    assert after_relink.expected_media_baseline == current.expected_media_baseline
    assert after_relink.streams == current.streams
    assert relink_session.observe().editing.history.entry_count == 1


def test_successful_accept_undo_redo_restores_exact_asset_state() -> None:
    current = asset(expected=None)
    session = session_with(current)
    committed = recovery.accept_current_media(
        session,
        accept_request(session, current, observed(current), transaction_id="accept-undo"),
    )
    assert isinstance(committed, recovery.ExpectedMediaCommitted)
    expected = session.observe().editing.version

    undone = session.editing.undo(expected=expected)
    assert undone.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.get_asset(current.id) == current
    assert session.observe().editing.history.cursor == 0

    redone = session.editing.redo(expected=session.observe().editing.version)
    assert redone.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.get_asset(current.id).expected_media_baseline == baseline()
    assert session.observe().editing.history.cursor == 1


def test_union_members_are_distinct_closed_frozen_slotted_types() -> None:
    _, empty = stage_session(suffix="recovery-union-import")
    imported = asset(asset_id="union-import", expected=baseline())
    committed = recovery.import_expected_media_asset(
        empty,
        import_request(empty, imported, observed(imported), transaction_id="union-committed"),
    )

    current = asset(expected=None)
    no_op_session = session_with(current)
    no_op = recovery.relink_expected_media_asset(
        no_op_session,
        relink_request(no_op_session, current.id, current, observed(current), transaction_id="union-no-op"),
    )
    rejected_session = stage_session(suffix="recovery-union-rejected")[1]
    missing_baseline = asset(asset_id="union-rejected", expected=None)
    rejected = recovery.import_expected_media_asset(
        rejected_session,
        import_request(rejected_session, missing_baseline, observed(missing_baseline), transaction_id="union-rejected"),
    )
    cancelled_session = session_with(current)
    cancelled = recovery.relink_expected_media_asset(
        cancelled_session,
        relink_request(
            cancelled_session,
            current.id,
            asset(media_target=target("/project/media/cancelled.mov")),
            observed(asset(media_target=target("/project/media/cancelled.mov"))),
            confirmed=False,
            transaction_id="union-cancelled",
        ),
    )

    stale_session = session_with(current)
    stale_request = relink_request(
        stale_session,
        current.id,
        asset(media_target=target("/project/media/stale.mov")),
        observed(asset(media_target=target("/project/media/stale.mov"))),
        transaction_id="union-stale",
    )
    stale_session.execute_editing(
        ProjectEditRequest(
            expected=stale_session.editing.observe().version,
            operations=(ReplaceProgramSettingsEdit(settings(width=1_280)),),
            name="Make union stale",
        )
    )
    stale = recovery.relink_expected_media_asset(stale_session, stale_request)

    failed = recovery.ExpectedMediaFailed(
        operation=recovery.ExpectedMediaOperation.RELINK,
        asset_id=current.id,
        state=no_op.before,
        project_revision=0,
        transaction_id="union-failed",
        failure=recovery.ExpectedMediaEditingFailure(
            recovery.ProjectEditingErrorCode.TRANSACTION_FAILED,
            "asset_state_mismatch",
            "assets[0]",
            {"nested": {"reason": "invalid"}},
        ),
    )

    assert isinstance(committed, recovery.ExpectedMediaCommitted)
    assert isinstance(no_op, recovery.ExpectedMediaNoOp)
    assert isinstance(rejected, recovery.ExpectedMediaRejected)
    assert isinstance(cancelled, recovery.ExpectedMediaCancelled)
    assert isinstance(stale, recovery.ExpectedMediaStale)
    assert isinstance(failed, recovery.ExpectedMediaFailed)
    members = (committed, no_op, rejected, cancelled, stale, failed)
    assert len({type(member) for member in members}) == 6
    for member in members:
        assert not hasattr(member, "__dict__")
        with pytest.raises(FrozenInstanceError):
            member.operation = recovery.ExpectedMediaOperation.IMPORT  # type: ignore[misc]

    with pytest.raises(TypeError):
        recovery.ExpectedMediaNoOp(  # type: ignore[call-arg]
            operation=recovery.ExpectedMediaOperation.RELINK,
            asset_id=current.id,
            state=no_op.before,
            project_revision=0,
            transaction_id="illegal-no-op",
            entry_id="illegal",
        )
    with pytest.raises(ValueError):
        recovery.ExpectedMediaStale(
            operation=recovery.ExpectedMediaOperation.RELINK,
            asset_id=current.id,
            state=stale.before,
            transaction_id="illegal-stale",
            reason=recovery.ExpectedMediaMutationReason.INVALID_REQUEST,
            expected=stale.expected,
            actual=stale.actual,
        )
    with pytest.raises(ValueError, match="source-context correlation difference"):
        recovery.ExpectedMediaStale(
            operation=recovery.ExpectedMediaOperation.RELINK,
            asset_id=current.id,
            state=stale.before,
            transaction_id="same-source-context",
            reason=recovery.ExpectedMediaMutationReason.SOURCE_CONTEXT_CHANGED,
            expected=stale.expected,
            actual=replace(stale.expected),
        )
    with pytest.raises(ValueError, match="edit correlation difference"):
        recovery.ExpectedMediaStale(
            operation=recovery.ExpectedMediaOperation.RELINK,
            asset_id=current.id,
            state=stale.before,
            transaction_id="same-project-correlation",
            reason=recovery.ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED,
            expected=stale.expected,
            actual=replace(stale.expected),
        )


def test_save_as_and_project_revision_make_complete_stale_correlations() -> None:
    current = asset(expected=None)
    session = session_with(current)
    candidate = asset(media_target=target("/project/media/save-as.mov"))
    request = relink_request(session, current.id, candidate, observed(candidate), transaction_id="save-as-stale")
    expected = request.correlation

    prepared_save = session._prepare_save_as(
        operation_id="save-as-for-recovery-stale",
        target=Path("E:/projects/recovery-save-as-stale.movix"),
    )
    assert isinstance(prepared_save, session_module._PreparedSave)
    session._commit_save_as(prepared_save)
    before = session.observe()
    stale = recovery.relink_expected_media_asset(session, request)
    assert isinstance(stale, recovery.ExpectedMediaStale)
    assert stale.reason is recovery.ExpectedMediaMutationReason.SOURCE_CONTEXT_CHANGED
    assert stale.expected == expected
    assert stale.actual.source_context_id == expected.source_context_id
    assert stale.actual.source_context_revision == expected.source_context_revision + 1
    assert stale.actual.edit_version.project_revision == expected.edit_version.project_revision
    assert session.observe().state == before.state
    assert session.observe().editing.history.entry_count == 0

    revision_session = session_with(current)
    revision_request = relink_request(
        revision_session,
        current.id,
        candidate,
        observed(candidate),
        transaction_id="project-revision-stale",
    )
    revision_session.execute_editing(
        ProjectEditRequest(
            expected=revision_session.editing.observe().version,
            operations=(ReplaceProgramSettingsEdit(settings(width=1_280)),),
            name="Change project revision",
        )
    )
    before_revision = revision_session.observe()
    stale_revision = recovery.relink_expected_media_asset(revision_session, revision_request)
    assert isinstance(stale_revision, recovery.ExpectedMediaStale)
    assert stale_revision.reason is recovery.ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED
    assert stale_revision.expected.edit_version.project_revision + 1 == stale_revision.actual.edit_version.project_revision
    assert revision_session.observe().state == before_revision.state
    assert revision_session.observe().editing.history.entry_count == 1


def test_request_captured_before_close_returns_structured_closed_failure() -> None:
    current = asset(expected=None)
    session = session_with(current)
    candidate = asset(media_target=target("/project/media/closed.mov"))
    request = relink_request(
        session,
        current.id,
        candidate,
        observed(candidate),
        transaction_id="closed-recovery",
    )
    before = session.observe()
    prepared_close = session._prepare_close(operation_id="close-before-recovery")
    assert isinstance(prepared_close, session_module._PreparedClose)
    session._begin_close(prepared_close)
    session._commit_close(operation_id=prepared_close.operation_id)

    terminal_context = session._observe_source_context()
    assert terminal_context.source_context_id == request.correlation.source_context_id
    assert terminal_context.source_context_revision == request.correlation.source_context_revision
    result = recovery.relink_expected_media_asset(session, request)

    assert isinstance(result, recovery.ExpectedMediaFailed)
    assert result.editing_error_code is recovery.ProjectEditingErrorCode.SESSION_STALE
    assert result.details == {"reason": "session_closed"}
    assert result.before.asset is None
    terminal = session.observe()
    assert terminal.state.status is session_module.ProjectSessionStatus.CLOSED
    assert terminal.state.project_revision == before.state.project_revision
    assert terminal.editing.history == before.editing.history
    assert terminal.editing.history.can_redo is False


def test_same_path_save_as_state_replacement_returns_structured_failure_not_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current = asset(expected=None)
    session = session_with(current)
    candidate = asset(media_target=target("/project/media/same-path-save-as.mov"))
    request = relink_request(
        session,
        current.id,
        candidate,
        observed(candidate),
        transaction_id="same-path-save-as",
    )
    before = session.observe()
    original_prepare = session_module.ProjectSession._prepare_asset_transaction

    def prepare_then_same_path_save_as(owner, transaction, **kwargs):
        prepared = original_prepare(owner, transaction, **kwargs)
        if isinstance(prepared, session_module.PreparedProjectCommit):
            prepared_save = owner._prepare_save_as(
                operation_id="same-path-save-as-operation",
                target=before.state.path,
            )
            assert isinstance(prepared_save, session_module._PreparedSave)
            owner._commit_save_as(prepared_save)
        return prepared

    monkeypatch.setattr(
        session_module.ProjectSession,
        "_prepare_asset_transaction",
        prepare_then_same_path_save_as,
    )

    result = recovery.relink_expected_media_asset(session, request)

    assert isinstance(result, recovery.ExpectedMediaFailed)
    assert result.editing_error_code is recovery.ProjectEditingErrorCode.PROJECT_STALE
    assert result.reason is recovery.ExpectedMediaMutationReason.TRANSACTION_FAILED
    assert result.details == {}
    after = session.observe()
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history == before.editing.history
    assert after.editing.history.can_redo is False


def test_observation_correlation_mismatch_is_rejected_without_mutation() -> None:
    current = asset(expected=None)
    session = session_with(current)
    candidate = asset(media_target=target("/project/media/fresh.mov"))
    wrong_target = asset(media_target=target("/project/media/other.mov"))
    observation = observed(candidate)
    request = recovery.ExpectedMediaRelinkRequest(
        correlation(session, wrong_target, observation),
        current.id,
        candidate,
        observation,
        transaction_id="observation-not-fresh",
    )
    before = session.observe()
    result = recovery.relink_expected_media_asset(session, request)
    assert isinstance(result, recovery.ExpectedMediaRejected)
    assert result.reason is recovery.ExpectedMediaMutationReason.OBSERVATION_NOT_FRESH
    assert session.observe().state == before.state
    assert session.observe().editing.history == before.editing.history


def test_failed_result_preserves_structured_editing_error_and_alias_safety() -> None:
    current = asset(expected=baseline())
    replacement = asset(
        media_target=target("/project/media/invalid-replacement.mov"),
        expected=baseline(),
        stream_id="replacement-stream",
    )
    session = session_with(current)
    project = session.observe().project
    editor = project.edit_timeline(project.timeline.id)
    track = editor.add_track(track_id="video-track", name="Video", kind=TrackKind.VIDEO)
    editor.insert_media_clip(
        track_id=track.id,
        asset_id=current.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        conform=ConformPolicy.NEAREST_FRAME,
        clip_id="clip-1",
    )
    session = stage_session(
        suffix="recovery-failed-structured",
        project=project,
    )[1]
    before = session.observe()
    result = recovery.replace_expected_media_asset(
        session,
        replace_request(
            session,
            current.id,
            replacement,
            observed(replacement),
            transaction_id="failed-structured",
        ),
    )
    assert isinstance(result, recovery.ExpectedMediaFailed)
    assert result.editing_error_code.value in {
        "mutation_conflict",
        "transaction_failed",
    }
    assert result.cause_code is None or isinstance(result.cause_code, str)
    assert result.cause_path is None or isinstance(result.cause_path, str)
    original_details = dict(result.details)
    result.details["mutated"] = True
    assert dict(result.details) == original_details
    assert session.observe().state == before.state
    assert session.observe().editing.history == before.editing.history


def test_all_non_mutating_statuses_preserve_redo_and_revision() -> None:
    current = asset(expected=None)
    session = session_with(current)
    session.execute_editing(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(ReplaceProgramSettingsEdit(settings(width=1_280)),),
            name="Create redo branch",
        )
    )
    undone = session.editing.undo(expected=session.editing.observe().version)
    assert undone.status is ProjectEditStatus.COMMITTED
    before = session.observe()
    candidate = asset(media_target=target("/project/media/no-op.mov"))
    stale = recovery.relink_expected_media_asset(
        session,
        relink_request(
            session,
            current.id,
            candidate,
            observed(candidate),
            confirmed=False,
            transaction_id="redo-preserving-cancel",
        ),
    )
    assert isinstance(stale, recovery.ExpectedMediaCancelled)
    after = session.observe()
    assert after.state == before.state
    assert after.editing.history == before.editing.history
    assert after.editing.history.can_redo


def test_opaque_and_foreign_evidence_never_enters_media_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opaque = asset(
        media_target=OpaqueLegacyMediaTarget("s3://bucket/camera.mov"),
        expected=None,
    )
    session = session_with(opaque)
    unresolved = AssetUnresolvedMedia(
        opaque.id,
        None,
        MediaObservationOutcome.UNKNOWN,
        MediaObservationReason.UNSUPPORTED_LOCATOR,
    )
    accepted = recovery.accept_current_media(
        session,
        accept_request(session, opaque, unresolved, transaction_id="opaque-accept"),
    )
    assert isinstance(accepted, recovery.ExpectedMediaRejected)
    assert accepted.reason is recovery.ExpectedMediaMutationReason.UNSUPPORTED_LOCATOR

    imported_opaque = asset(
        asset_id="opaque-import",
        media_target=OpaqueLegacyMediaTarget("legacy://camera"),
    )
    import_unresolved = AssetUnresolvedMedia(
        imported_opaque.id,
        None,
        MediaObservationOutcome.UNKNOWN,
        MediaObservationReason.UNSUPPORTED_LOCATOR,
    )
    imported = recovery.import_expected_media_asset(
        session,
        import_request(session, imported_opaque, import_unresolved, transaction_id="opaque-import"),
    )
    assert isinstance(imported, recovery.ExpectedMediaRejected)
    assert imported.reason is recovery.ExpectedMediaMutationReason.UNSUPPORTED_LOCATOR

    replaced = recovery.replace_expected_media_asset(
        session,
        replace_request(session, opaque.id, opaque, unresolved, transaction_id="opaque-replace"),
    )
    assert isinstance(replaced, recovery.ExpectedMediaRejected)
    assert replaced.reason is recovery.ExpectedMediaMutationReason.UNSUPPORTED_LOCATOR

    foreign_candidate = asset(
        asset_id=opaque.id,
        media_target=target("/project/media/foreign.mov"),
    )
    unavailable = AssetUnavailableMedia(
        opaque.id,
        observed(foreign_candidate).location,
        MediaObservationOutcome.OFFLINE,
        MediaObservationReason.TARGET_NOT_ADDRESSABLE_ON_HOST,
    )
    foreign = recovery.relink_expected_media_asset(
        session,
        relink_request(session, opaque.id, foreign_candidate, unavailable, transaction_id="foreign-host"),
    )
    assert isinstance(foreign, recovery.ExpectedMediaFailed)
    assert foreign.reason is recovery.ExpectedMediaMutationReason.TARGET_NOT_ADDRESSABLE_ON_HOST
    assert session.observe().editing.history.entry_count == 0

    monkeypatch.setattr(
        media_observation,
        "probe_local_media",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("probe")),
    )
    source = inspect.getsource(recovery)
    assert "observe_media_target(" not in source
    assert "probe_local_media(" not in source
    assert ".stat(" not in source
    assert "os.getcwd" not in source
    assert "parse_uri" not in source


def test_private_requests_and_results_are_frozen_slotted_and_alias_safe() -> None:
    candidate = asset(asset_id="alias-safe", expected=baseline())
    _, session = stage_session(suffix="recovery-alias-safe")
    observation = observed(candidate)
    request = import_request(session, candidate, observation, transaction_id="alias-safe")
    with pytest.raises(FrozenInstanceError):
        request.confirmed = False  # type: ignore[misc]
    assert not hasattr(request, "__dict__")
    assert tuple(field.name for field in fields(request)) == (
        "correlation",
        "candidate",
        "observation",
        "confirmed",
        "transaction_id",
    )
    assert not hasattr(request, "fresh")

    result = recovery.import_expected_media_asset(session, request)
    candidate._metadata["mutated_after_commit"] = True
    assert isinstance(result, recovery.ExpectedMediaCommitted)
    assert result.after.asset is not candidate
    assert "mutated_after_commit" not in result.after.asset.metadata
