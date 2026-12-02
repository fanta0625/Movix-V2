"""The Chat edit message written through the one editing transaction.

One Direct-edit Send carries its own authorization to write, so the validated
plan goes through the existing ``EDIT_APPLY_AI_CANDIDATE`` command and the one
``ProjectSession`` editing transaction. These tests drive that against the real
``Workspace``/``WorkspaceCommandRouter`` and pin the transaction facts: exactly
one history entry named ``AI chat edit``, one Undo that reverts the whole batch,
one Redo that restores it, and a refused Apply that changes no Project, history,
dirty, revision or redo-branch fact.
"""

from __future__ import annotations

import json
from pathlib import Path

from movix.app import (
    ApplyAiIncrementalCandidatePayload,
    CommandId,
    CommandResultStatus,
    OpenWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.app._ai_candidate_plan import (
    build_candidate_edit_request,
    candidate_edit_operations,
    candidate_preview_project,
    resolve_candidate_snapshot,
)
from movix.app._ai_chat_edit import (
    CHAT_EDIT_SCHEMA,
    AiChatEditLocalContext,
    build_chat_edit_context,
    parse_chat_edit_response,
    resolve_chat_edit_target,
)
from movix.app._ai_incremental_candidate import format_exact_seconds
from movix.core import Time, create_project_semantic_snapshot
from movix.editing import ProjectEditRequest

from movix.app._ai_chat_edit import (
    AiChatEditLocalContext,
    build_chat_edit_context,
    resolve_chat_edit_target,
)
from tests.app.test_ai_chat_edit import (
    _audio_only_project,
    _document,
    _fence,
    _gapped_project,
    _op,
)
from tests.app.test_ai_incremental_candidate import _project, _two_clips


def _open_via_router(tmp_path: Path, project):
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    source = tmp_path / "chat-edit.movix"
    project.save_json(source)
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "open-chat-edit",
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
    return {
        "project": create_project_semantic_snapshot(observation.project),
        "history": observation.editing.history,
        "dirty": observation.state.is_dirty,
        "revision": observation.state.project_revision,
        "version": observation.editing.version,
    }


def _document(context, operations: list[dict[str, object]]):
    return {
        "schema": CHAT_EDIT_SCHEMA,
        "authorization_id": context.authorization_id,
        "target": {
            "project_id": context.binding.project_id,
            "sequence_id": context.binding.sequence_id,
            "timeline_id": context.binding.graph_id,
            "editing_version": context.binding.project_revision,
        },
        "operations": operations,
        "assumptions": [],
        "unsupported": [],
        "warnings": [],
    }


def _fence(document: dict[str, object]) -> str:
    return "Here is the edit.\n\n```json\n" + json.dumps(document) + "\n```"


def _frozen_plan(router, session, *, operations):
    snapshot = _live_snapshot(router, session)
    context = build_chat_edit_context(
        target=resolve_chat_edit_target(
            snapshot,
            local_context=AiChatEditLocalContext(
                selection_clip_ids=("clip-2",),
                primary_clip_id="clip-2",
                playhead=Time.seconds(3),
            ),
        ),
        command="lower the level of the first clip and trim the second",
    )
    clip_one = next(
        item for item in context.clips if item.clip_id == "clip-1"
    )
    clip_two = next(
        item for item in context.clips if item.clip_id == "clip-2"
    )
    plan = parse_chat_edit_response(
        _fence(_document(context, operations(context, clip_one, clip_two))),
        context=context,
        project=snapshot.project,
        request_id="request-1",
    )
    return snapshot, plan


def _operations(context, clip_one, clip_two):
    def record(clip):
        return {
            "start": format_exact_seconds(clip.record_range.start),
            "duration": format_exact_seconds(clip.record_range.duration),
        }

    return [
        {
            "id": "op-level",
            "kind": "set_audio_level",
            "clip_id": "clip-1",
            "track_id": clip_one.track_id,
            "record_range": record(clip_one),
            "level_db": "-6",
        },
        {
            "id": "op-trim",
            "kind": "trim_end",
            "clip_id": "clip-2",
            "track_id": clip_two.track_id,
            "record_range": record(clip_two),
            "new_record_end": "6",
        },
    ]


def test_one_message_is_one_history_entry_with_one_undo_and_redo(
    tmp_path: Path,
) -> None:
    _workspace, router, session = _open_via_router(
        tmp_path, _two_clips(_project())
    )
    snapshot, plan = _frozen_plan(
        router, session, operations=_operations
    )
    request = build_candidate_edit_request(
        plan, expected=snapshot.identity.edit_version
    )
    assert request.name == "AI chat edit"
    assert request.operations == candidate_edit_operations(plan)
    expected = candidate_preview_project(plan, project=snapshot.project)

    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(
            request, plan, plan.candidate_id
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED

    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == (
        create_project_semantic_snapshot(expected)
    )
    assert after.editing.history.entry_count == 1
    assert after.editing.history.next_undo.name == "AI chat edit"
    assert after.state.is_dirty is True
    trimmed = after.project.timeline.get_clip("clip-2")
    assert trimmed.timeline_range.end == Time.seconds(6)
    first = after.project.timeline.get_clip("clip-1")
    audio = [item for item in first.elements if item.kind.value == "audio"]
    assert audio[0].mix.level_db == -6

    undone = _dispatch(router, CommandId.EDIT_UNDO)
    assert undone.status is CommandResultStatus.EXECUTED
    undone_state = session.observe()
    assert create_project_semantic_snapshot(undone_state.project) == (
        create_project_semantic_snapshot(snapshot.project)
    )
    assert undone_state.editing.history.can_redo is True

    redone = _dispatch(router, CommandId.EDIT_REDO)
    assert redone.status is CommandResultStatus.EXECUTED
    assert create_project_semantic_snapshot(
        session.observe().project
    ) == create_project_semantic_snapshot(expected)


def test_a_moved_baseline_refuses_the_write_with_zero_side_effects(
    tmp_path: Path,
) -> None:
    _workspace, router, session = _open_via_router(
        tmp_path, _two_clips(_project())
    )
    snapshot, plan = _frozen_plan(
        router, session, operations=_operations
    )
    request = build_candidate_edit_request(
        plan, expected=snapshot.identity.edit_version
    )
    # The user edits the Project while the request runs: the frozen plan no
    # longer describes the Timeline Apply would write.
    session.editing.execute(
        ProjectEditRequest(
            session.observe().editing.version,
            candidate_edit_operations(plan)[:1],
            "manual change",
        )
    )
    before = _facts(session.observe())
    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(
            request, plan, plan.candidate_id
        ),
    )
    assert result.status is not CommandResultStatus.EXECUTED
    after = _facts(session.observe())
    for key, value in before.items():
        assert after[key] == value, key
    assert after["history"].next_undo.name == "manual change"


def test_a_payload_of_another_candidate_is_refused(tmp_path: Path) -> None:
    _workspace, router, session = _open_via_router(
        tmp_path, _two_clips(_project())
    )
    snapshot, plan = _frozen_plan(
        router, session, operations=_operations
    )
    request = build_candidate_edit_request(
        plan, expected=snapshot.identity.edit_version
    )
    before = _facts(session.observe())
    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(
            request, plan, f"{plan.candidate_id}-other"
        ),
    )
    assert result.status is not CommandResultStatus.EXECUTED
    after = _facts(session.observe())
    for key, value in before.items():
        assert after[key] == value, key
    assert after["history"].entry_count == 0


def _audio_only_plan(router, session):
    snapshot = _live_snapshot(router, session)
    context = build_chat_edit_context(
        target=resolve_chat_edit_target(
            snapshot,
            local_context=AiChatEditLocalContext(
                selection_clip_ids=("clip-audio",),
                primary_clip_id="clip-audio",
                playhead=Time.seconds(0),
            ),
        ),
        command="play the voice at double speed",
    )
    plan = parse_chat_edit_response(
        _fence(
            _document(
                context,
                [_op(context, "set_speed", "clip-audio", speed="2")],
            )
        ),
        context=context,
        project=snapshot.project,
        request_id="request-audio-speed",
    )
    return snapshot, plan


def test_an_audio_only_speed_is_one_transaction_with_one_undo_and_redo(
    tmp_path: Path,
) -> None:
    from movix.core import Time

    _workspace, router, session = _open_via_router(
        tmp_path, _audio_only_project()
    )
    snapshot, plan = _audio_only_plan(router, session)
    assert plan.edits
    request = build_candidate_edit_request(
        plan, expected=snapshot.identity.edit_version
    )
    expected = candidate_preview_project(plan, project=snapshot.project)
    assert expected.timeline.get_clip("clip-audio").speed == 2

    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(
            request, plan, plan.candidate_id
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED

    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == (
        create_project_semantic_snapshot(expected)
    )
    assert after.editing.history.entry_count == 1
    assert after.editing.history.next_undo.name == "AI chat edit"
    retimed = after.project.timeline.get_clip("clip-audio")
    assert retimed.timeline_range.duration == Time.seconds(2)
    assert retimed.compositing is None

    assert _dispatch(router, CommandId.EDIT_UNDO).status is (
        CommandResultStatus.EXECUTED
    )
    undone = session.observe()
    assert create_project_semantic_snapshot(undone.project) == (
        create_project_semantic_snapshot(snapshot.project)
    )
    assert undone.project.timeline.get_clip("clip-audio").speed == 1
    assert _dispatch(router, CommandId.EDIT_REDO).status is (
        CommandResultStatus.EXECUTED
    )
    assert create_project_semantic_snapshot(
        session.observe().project
    ) == create_project_semantic_snapshot(expected)


def test_a_plan_with_unsupported_items_is_refused_by_the_apply_gate(
    tmp_path: Path,
) -> None:
    from dataclasses import replace

    _workspace, router, session = _open_via_router(
        tmp_path, _two_clips(_project())
    )
    snapshot, plan = _frozen_plan(
        router, session, operations=_operations
    )
    # A parsed answer can never carry this; a direct caller of the Apply gate
    # must still not write a partially expressible request.
    unsupported_plan = replace(
        plan, unsupported=("add a cross dissolve",)
    )
    request = build_candidate_edit_request(
        unsupported_plan, expected=snapshot.identity.edit_version
    )
    before = _facts(session.observe())
    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(
            request, unsupported_plan, unsupported_plan.candidate_id
        ),
    )
    assert result.status is not CommandResultStatus.EXECUTED
    after = _facts(session.observe())
    for key, value in before.items():
        assert after[key] == value, key
    assert after["history"].entry_count == 0


def test_close_gap_over_three_clips_commits_one_contiguous_layout(
    tmp_path: Path,
) -> None:
    from movix.core import Time

    _workspace, router, session = _open_via_router(
        tmp_path, _gapped_project()
    )
    snapshot = _live_snapshot(router, session)
    context = build_chat_edit_context(
        target=resolve_chat_edit_target(
            snapshot,
            local_context=AiChatEditLocalContext(
                selection_clip_ids=(),
                primary_clip_id=None,
                playhead=Time.zero(),
            ),
        ),
        command="trim the first clip to one second and close the gaps",
    )
    plan = parse_chat_edit_response(
        _fence(
            _document(
                context,
                [
                    _op(context, "trim_end", "clip-1", new_record_end="1"),
                    {
                        "id": "op-gap",
                        "kind": "close_gap",
                        "track_id": "track-1",
                        "depends_on": ["op-trim_end-clip-1"],
                    },
                ],
            )
        ),
        context=context,
        project=snapshot.project,
        request_id="request-close-gap",
    )
    request = build_candidate_edit_request(
        plan, expected=snapshot.identity.edit_version
    )
    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(
            request, plan, plan.candidate_id
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED

    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.editing.history.next_undo.name == "AI chat edit"
    track = after.project.timeline.get_track("track-1")
    assert tuple(
        (item.timeline_range.start, item.timeline_range.end)
        for item in sorted(track.items, key=lambda item: item.timeline_range.start)
    ) == (
        (Time.zero(), Time.seconds(1)),
        (Time.seconds(1), Time.seconds(3)),
        (Time.seconds(3), Time.seconds(5)),
    )
    # The other Media Track never moved.
    other = after.project.timeline.get_track("track-2")
    assert tuple(
        (item.timeline_range.start, item.timeline_range.end)
        for item in other.items
    ) == ((Time.zero(), Time.seconds(1)),)

    assert _dispatch(router, CommandId.EDIT_UNDO).status is (
        CommandResultStatus.EXECUTED
    )
    undone = session.observe().project.timeline.get_track("track-1")
    assert tuple(
        (item.timeline_range.start, item.timeline_range.end)
        for item in sorted(
            undone.items, key=lambda item: item.timeline_range.start
        )
    ) == (
        (Time.zero(), Time.seconds(2)),
        (Time.seconds(3), Time.seconds(5)),
        (Time.seconds(7), Time.seconds(9)),
    )

# -- the widened command families, still one transaction --------------------


def _coverage_plan(router, session):
    """One message that touches Clips, a Track, a transition and a caption."""

    snapshot = _live_snapshot(router, session)
    context = build_chat_edit_context(
        target=resolve_chat_edit_target(
            snapshot,
            local_context=AiChatEditLocalContext(
                selection_clip_ids=("clip-2",),
                primary_clip_id="clip-2",
                playhead=Time.seconds(1),
            ),
        ),
        command="split the selected clip, mute the track and grade the first",
    )
    clip_one = next(
        item for item in context.clips if item.clip_id == "clip-1"
    )
    clip_two = next(
        item for item in context.clips if item.clip_id == "clip-2"
    )

    def record(clip):
        return {
            "start": format_exact_seconds(clip.record_range.start),
            "duration": format_exact_seconds(clip.record_range.duration),
        }

    operations = [
        {
            "id": "op-split",
            "kind": "split_clip",
            "clip_id": "clip-2",
            "track_id": clip_two.track_id,
            "record_range": record(clip_two),
            "at": "4",
        },
        {
            "id": "op-mute",
            "kind": "set_track_mute",
            "track_id": clip_two.track_id,
            "muted": True,
        },
        {
            "id": "op-grade",
            "kind": "set_color",
            "clip_id": "clip-1",
            "track_id": clip_one.track_id,
            "record_range": record(clip_one),
            "saturation": "0",
        },
        {
            "id": "op-effect",
            "kind": "add_effect",
            "clip_id": "clip-1",
            "track_id": clip_one.track_id,
            "record_range": record(clip_one),
            "effect": "blur",
        },
    ]
    plan = parse_chat_edit_response(
        _fence(_document(context, operations)),
        context=context,
        project=snapshot.project,
        request_id="request-coverage",
    )
    return snapshot, plan


def test_the_widened_families_commit_one_entry_and_survive_a_reopen(
    tmp_path: Path,
) -> None:
    _workspace, router, session = _open_via_router(
        tmp_path, _two_clips(_project())
    )
    snapshot, plan = _coverage_plan(router, session)
    request = build_candidate_edit_request(
        plan, expected=snapshot.identity.edit_version
    )
    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(request, plan, plan.candidate_id),
    )
    assert result.status is CommandResultStatus.EXECUTED
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.editing.history.next_undo.name == "AI chat edit"
    track = after.project.timeline.get_track("track-1")
    assert track.muted is True
    assert len(track.items) == 3
    first = after.project.timeline.get_clip("clip-1")
    assert first.color.saturation == 0
    assert len(first.effects) == 1
    assert first.effects[0].kind.value == "blur"

    # The committed result is the same value the isolated preview showed.
    expected = candidate_preview_project(plan, project=snapshot.project)
    assert create_project_semantic_snapshot(after.project) == (
        create_project_semantic_snapshot(expected)
    )

    # Save and reopen: the widened families are ordinary Project content.
    reopened_path = tmp_path / "reopened.movix"
    after.project.save_json(reopened_path)
    from movix.core import Project as CoreProject

    reopened = CoreProject.load_json(reopened_path)
    assert create_project_semantic_snapshot(reopened) == (
        create_project_semantic_snapshot(after.project)
    )

    undone = _dispatch(router, CommandId.EDIT_UNDO)
    assert undone.status is CommandResultStatus.EXECUTED
    undone_state = session.observe()
    assert create_project_semantic_snapshot(undone_state.project) == (
        create_project_semantic_snapshot(snapshot.project)
    )
    redone = _dispatch(router, CommandId.EDIT_REDO)
    assert redone.status is CommandResultStatus.EXECUTED
    assert create_project_semantic_snapshot(
        session.observe().project
    ) == create_project_semantic_snapshot(after.project)
