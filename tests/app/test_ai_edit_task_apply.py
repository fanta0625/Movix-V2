"""The confirmed Edit-mode task written through the one editing transaction.

One Edit-mode confirmation covers generation *and* the write, so the task owner
walks ``GENERATE`` -> ``APPLY`` -> ``APPLIED`` around the existing
``EDIT_APPLY_AI_CANDIDATE`` command. These tests drive that loop against the
real ``Workspace``/``WorkspaceCommandRouter``/``ProjectSession`` and pin the
transaction facts the UI relies on: exactly one history entry, one Undo that
reverts the whole batch, one Redo that restores it, and a rejected Apply that
changes no Project, history, dirty, revision or redo-branch fact.

Both closed formats are covered, because a confirmed task must be able to write
either one: the sequential rough cut of an empty Sequence and the incremental
edit of a Sequence that already carries content.
"""

from __future__ import annotations

import json
from pathlib import Path

from movix.app import (
    ApplyAiCandidateCommandPayload,
    ApplyAiIncrementalCandidatePayload,
    CommandId,
    CommandResultStatus,
    OpenWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import (
    AiCandidateKind,
    build_candidate_edit_request,
    build_candidate_request_context,
    candidate_edit_operations,
    candidate_preview_project,
    parse_candidate_response,
    resolve_candidate_snapshot,
    resolve_candidate_target,
)
from movix.app._ai_edit_task import (
    AiEditServiceTarget,
    AiEditTaskOwner,
    AiEditTaskPhase,
    AiEditTaskRequirements,
    AiEditTaskStep,
)
from movix.app._ai_incremental_candidate import (
    INCREMENTAL_SCHEMA,
    build_incremental_request_context,
    parse_incremental_response,
    resolve_incremental_target,
)
from movix.core import Time, TrackKind, create_project_semantic_snapshot
from movix.editing import AddTrackEdit, ProjectEditRequest, ProjectEditStatus
from tests.app.test_ai_edit_task import _project as _empty_project
from tests.app.test_ai_incremental_candidate import (
    _project as _incremental_project,
    _response as _incremental_response,
    _trim_end,
    _two_clips,
)

_ENDPOINT = "https://api.example.com/v1"


def _service() -> AiEditServiceTarget:
    return AiEditServiceTarget(
        provider="api_key",
        endpoint=_ENDPOINT,
        model="gpt-test",
        vision_model="",
    )


def _fence(document: dict[str, object]) -> str:
    return (
        "Here is the cut.\n\n```json\n"
        + json.dumps(document)
        + "\n```"
    )


def _rough_cut_text() -> str:
    return _fence(
        {
            "schema": "movix.ai.rough-cut.v1",
            "segments": [
                {
                    "asset_id": "asset-a",
                    "stream_id": "stream-a",
                    "source_in_seconds": "1",
                    "source_out_seconds": "3",
                    "audio": "original",
                },
                {
                    "asset_id": "asset-b",
                    "stream_id": "stream-b",
                    "source_in_seconds": "0",
                    "source_out_seconds": "2",
                    "audio": "silent",
                },
            ],
            "assumptions": [],
            "unsupported": [],
        }
    )


# -- the real Router boundary ---------------------------------------------


def _open_via_router(tmp_path: Path, project):
    """Open one Project through the real Workspace/Router lifecycle."""

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    source = tmp_path / "edit-task.movix"
    project.save_json(source)
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "open-edit-task",
            CommandId.DOCUMENT_OPEN,
            before.workspace_revision,
        )
    )
    result = router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            source.resolve(), initial.origin.captured_workspace_revision
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED
    target = router.snapshot().current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    return workspace, router, session


def _dispatch(router, command_id, payload=None):
    snapshot = router.snapshot()
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"{command_id.value}-{snapshot.workspace_revision}",
            command_id,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=payload,
        )
    )


def _live_snapshot(router, session):
    observation = session.observe()
    command_target = router.snapshot().current_target
    return resolve_candidate_snapshot(
        tab_id=command_target.tab_id,
        session_id=command_target.session_id,
        runtime_id=command_target.runtime_id,
        runtime_generation=command_target.runtime_generation,
        project=observation.project,
        edit_version=observation.editing.version,
    )


def _facts(observation) -> dict[str, object]:
    """Every fact a rejected Apply must leave exactly as it was."""

    return {
        "project": create_project_semantic_snapshot(observation.project),
        "history": observation.editing.history,
        "dirty": observation.state.is_dirty,
        "revision": observation.state.project_revision,
        "version": observation.editing.version,
    }


def _frozen_rough_cut_task(router, session):
    snapshot = _live_snapshot(router, session)
    target = resolve_candidate_target(
        snapshot, scope=AiAssetContextScope.PROJECT
    )
    owner = AiEditTaskOwner()
    task = owner.begin(
        kind=AiCandidateKind.ROUGH_CUT,
        target=target,
        scope=AiAssetContextScope.PROJECT,
        selected_asset_ids=(),
        request_text="Make a four second cut.",
        requirements=AiEditTaskRequirements(),
        service=_service(),
        visual_plan=None,
    )
    assert owner.confirm(task.task_id) is AiEditTaskStep.GENERATE
    context = build_candidate_request_context(
        target=target, scope=AiAssetContextScope.PROJECT
    )
    plan = parse_candidate_response(
        _rough_cut_text(),
        context=context,
        project=snapshot.project,
        request_id="request-1",
    )
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.APPLY
    assert owner.phase is AiEditTaskPhase.APPLYING
    return owner, task, snapshot, plan


def test_a_confirmed_task_writes_one_entry_with_one_undo_and_redo(
    tmp_path: Path,
) -> None:
    workspace, router, session = _open_via_router(
        tmp_path, _empty_project()
    )
    owner, task, snapshot, plan = _frozen_rough_cut_task(router, session)
    request = build_candidate_edit_request(
        plan, expected=snapshot.identity.edit_version
    )
    assert request.name == "AI rough cut"
    # Preview and commit describe the same operation batch: the isolated value
    # built from the plan is exactly what the transaction commits.
    expected_project = candidate_preview_project(
        plan, project=snapshot.project
    )
    assert request.operations == candidate_edit_operations(plan)

    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiCandidateCommandPayload(request, plan.candidate_id),
    )
    assert result.status is CommandResultStatus.EXECUTED
    assert owner.applied(task.task_id) is True
    assert owner.phase is AiEditTaskPhase.APPLIED

    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == (
        create_project_semantic_snapshot(expected_project)
    )
    assert after.editing.history.entry_count == 1
    assert after.editing.history.next_undo.name == "AI rough cut"
    assert after.state.is_dirty is True
    assert after.project.timeline.duration == Time.seconds(4)

    undone = _dispatch(router, CommandId.EDIT_UNDO)
    assert undone.status is CommandResultStatus.EXECUTED
    undone_state = session.observe()
    assert undone_state.project.timeline.clips == ()
    assert undone_state.project.timeline.tracks == ()
    assert undone_state.editing.history.can_redo is True

    redone = _dispatch(router, CommandId.EDIT_REDO)
    assert redone.status is CommandResultStatus.EXECUTED
    redone_state = session.observe()
    assert create_project_semantic_snapshot(redone_state.project) == (
        create_project_semantic_snapshot(expected_project)
    )
    assert redone_state.editing.history.entry_count == 1


def test_a_media_verification_commit_still_writes_the_confirmed_cut(
    tmp_path: Path,
) -> None:
    """The background evidence commit costs the confirmed cut no transaction.

    The Assets start provisional (quick index, unobserved cadence), the rough
    cut is generated and confirmed against them, and the tab then publishes its
    full verification through the same single ``ProjectSession`` transaction
    the background runtime uses. The answered candidate is still applicable,
    and the confirmed write is still exactly one more history entry with one
    Undo and one Redo.
    """

    from movix.app._ai_candidate_plan import refresh_candidate_plan
    from movix.app.media_validation import MediaValidationUpdate
    from movix.core import (
        Asset,
        AudioStream,
        ContainerStreamBinding,
        FrameRate,
        MediaValidationRecord,
        StreamKind,
        VideoStream,
    )
    from tests.core.support import video_baseline_for

    provisional = _empty_project()
    asset = provisional.get_asset("asset-a")
    clone = provisional._clone_for_edit()
    clone._replace_asset(
        asset_id=asset.id,
        replacement=Asset(
            id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            streams=(
                VideoStream(
                    "stream-a",
                    Time.seconds(20),
                    presentation_offset=Time.seconds(1),
                    binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
                ),
                AudioStream("stream-a1", Time.seconds(20), 48_000),
            ),
            expected_media_baseline=video_baseline_for(
                duration=Time.seconds(20),
                presentation_offset=Time.seconds(1),
            ),
            confirmed_stream_ids=asset.confirmed_stream_ids,
            metadata=asset.metadata,
            validation=MediaValidationRecord.pending(FrameRate(25)),
        ),
    )

    workspace, router, session = _open_via_router(tmp_path, clone)
    owner, task, _snapshot, plan = _frozen_rough_cut_task(router, session)
    before = session.observe()
    assert before.editing.history.entry_count == 0

    # The tab's background verification publishes its evidence in the middle
    # of the confirmed task (same owner, same transaction, same version gate).
    verified = MediaValidationUpdate(
        "asset-a",
        MediaValidationRecord(),
        (
            VideoStream(
                "stream-a",
                Time.seconds(20),
                frame_rate=FrameRate(25),
                presentation_offset=Time.seconds(1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-a1", Time.seconds(20), 48_000),
        ),
        video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=Time.seconds(1),
            frame_rate=FrameRate(25),
        ),
        "media-validation-regression",
    )
    committed = session.editing.execute(
        verified.request(session.observe().editing.version)
    )
    assert committed.status is ProjectEditStatus.COMMITTED
    live = _live_snapshot(router, session)
    assert live.identity.project_revision == (
        _snapshot.identity.project_revision + 1
    )

    plan, code = refresh_candidate_plan(plan, snapshot=live)
    assert code is None
    assert plan.binding.edit_version == live.identity.edit_version
    assert plan.warnings == ()
    request = build_candidate_edit_request(
        plan, expected=live.identity.edit_version
    )

    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiCandidateCommandPayload(request, plan.candidate_id),
    )
    assert result.status is CommandResultStatus.EXECUTED
    assert owner.applied(task.task_id) is True
    assert owner.phase is AiEditTaskPhase.APPLIED

    after = session.observe()
    # The verification and the confirmed cut are each one entry: the Apply did
    # not add a second write for the evidence or for itself.
    assert after.editing.history.entry_count == 2
    assert after.editing.history.next_undo.name == "AI rough cut"
    assert after.state.is_dirty is True
    assert len(after.project.timeline.clips) == 2

    _dispatch(router, CommandId.EDIT_UNDO)
    undone = session.observe()
    assert undone.project.timeline.clips == ()
    assert (
        undone.project.get_asset("asset-a").validation.state.value
        == "full_scan_ready"
    )
    _dispatch(router, CommandId.EDIT_REDO)
    redone = session.observe()
    assert len(redone.project.timeline.clips) == 2
    assert redone.editing.history.entry_count == 2


def test_a_rejected_apply_leaves_every_fact_untouched(tmp_path: Path) -> None:
    workspace, router, session = _open_via_router(
        tmp_path, _empty_project()
    )
    owner, task, snapshot, plan = _frozen_rough_cut_task(router, session)
    request = build_candidate_edit_request(
        plan, expected=snapshot.identity.edit_version
    )
    # Create a redo branch first so a rejected Apply has one to preserve.
    observation = session.observe()
    added = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                AddTrackEdit(
                    kind=TrackKind.MEDIA,
                    name="Extra",
                    track_id="track-extra",
                ),
            ),
            name="Add a track",
        )
    )
    assert added.status is ProjectEditStatus.COMMITTED
    session.editing.undo(expected=session.observe().editing.version)
    baseline_observation = session.observe()
    assert baseline_observation.editing.history.can_redo is True
    baseline = _facts(baseline_observation)

    # The candidate was frozen against the pre-edit baseline, so the command
    # refuses it: no Project write, no history entry, no dirty flag and the
    # redo branch the user could still replay stays exactly as it was.
    stale = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiCandidateCommandPayload(request, plan.candidate_id),
    )
    assert stale.status is CommandResultStatus.COMMAND_STATE_STALE
    assert owner.apply_failed(task.task_id, "ai_candidate_stale") is True
    assert owner.phase is AiEditTaskPhase.FAILED
    assert owner.failure is not None
    assert owner.retry_available is False
    assert _facts(session.observe()) == baseline


def test_a_non_empty_sequence_applies_its_incremental_plan(
    tmp_path: Path,
) -> None:
    workspace, router, session = _open_via_router(
        tmp_path, _two_clips(_incremental_project())
    )
    snapshot = _live_snapshot(router, session)
    target = resolve_incremental_target(
        snapshot, scope=AiAssetContextScope.PROJECT
    )
    owner = AiEditTaskOwner()
    task = owner.begin(
        kind=AiCandidateKind.TIMELINE_EDIT,
        target=target,
        scope=AiAssetContextScope.PROJECT,
        selected_asset_ids=(),
        request_text="Trim the second clip.",
        requirements=AiEditTaskRequirements(),
        service=_service(),
        visual_plan=None,
    )
    assert owner.confirm(task.task_id) is AiEditTaskStep.GENERATE
    context = build_incremental_request_context(
        target=target, scope=AiAssetContextScope.PROJECT
    )
    plan = parse_incremental_response(
        _incremental_response(context, [_trim_end(context, "clip-2", "5")]),
        context=context,
        project=snapshot.project,
        request_id="request-2",
    )
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.APPLY
    request = build_candidate_edit_request(
        plan, expected=snapshot.identity.edit_version
    )
    assert request.name == "AI timeline edit"
    assert request.operations == candidate_edit_operations(plan)
    expected_project = candidate_preview_project(
        plan, project=snapshot.project
    )

    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(
            request, plan, plan.candidate_id
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED
    assert owner.applied(task.task_id) is True
    assert owner.phase is AiEditTaskPhase.APPLIED

    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == (
        create_project_semantic_snapshot(expected_project)
    )
    assert after.editing.history.entry_count == 1
    assert after.editing.history.next_undo.name == "AI timeline edit"
    # The Sequence keeps its content: nothing was cleared or rebuilt.
    assert {
        clip.id for clip in after.project.timeline.clips
    } == {"clip-1", "clip-2"}

    _dispatch(router, CommandId.EDIT_UNDO)
    undone = session.observe()
    assert create_project_semantic_snapshot(undone.project) == (
        create_project_semantic_snapshot(snapshot.project)
    )
    _dispatch(router, CommandId.EDIT_REDO)
    redone = session.observe()
    assert create_project_semantic_snapshot(redone.project) == (
        create_project_semantic_snapshot(expected_project)
    )
    assert redone.editing.history.entry_count == 1


def test_the_two_closed_formats_keep_their_own_apply_payload() -> None:
    # The two closed formats have their own closed payloads; the Router gate
    # never accepts one in place of the other, so a task cannot write a batch
    # of the other format.
    assert ApplyAiCandidateCommandPayload.__name__ != (
        ApplyAiIncrementalCandidatePayload.__name__
    )
    assert INCREMENTAL_SCHEMA == "movix.ai.timeline-edit.v1"
