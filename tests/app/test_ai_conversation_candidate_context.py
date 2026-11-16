"""The rough-cut request context travels through the one conversation runtime.

A rough-cut generation is not a second request runtime: it is one
``AiConversationOwner`` request carrying a different frozen context. These
tests pin that:

* the context is one system turn and the user's own text stays theirs;
* a candidate context and a read-only Asset context are different
  authorizations, so neither leaks into the other's provider history;
* retry re-sends the frozen rough-cut context.
"""

from __future__ import annotations

from fractions import Fraction

from movix.app._ai_asset_context import (
    AiAssetContextScope,
    build_asset_context_snapshot,
)
from movix.app._ai_assistant_identity import ASSISTANT_IDENTITY
from movix.app._ai_candidate_plan import (
    AiCandidateContext,
    build_candidate_request_context,
    candidate_preview_project,
    parse_candidate_response,
    resolve_candidate_snapshot,
    resolve_candidate_target,
)
from movix.app._ai_incremental_candidate import (
    AiIncrementalContext,
    build_incremental_request_context,
    resolve_incremental_target,
)
from movix.app._ai_conversation import AiConversationOwner, AiMessageState
from movix.app._ai_provider import AiChatRole, AiFailureCode
from movix.app._ai_provider_fakes import (
    FakeChatProvider,
    FakeChatScript,
    provider_failure,
)
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    VideoStream,
)
from movix.editing import ProjectEditVersion

from tests.app.test_ai_conversation_asset_context import (
    _Recording,
    _owner,
    _wait,
)
from tests.core.support import local_media_target, video_baseline_for

_RATE = FrameRate(25)


def _project() -> Project:
    project = Project.create(
        name="Candidate chat",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=Time.zero(),
            frame_rate=_RATE,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-a1", Time.seconds(20), 48_000),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1"),
    )
    return project


def _snapshot(project: Project | None = None, *, revision: int = 0):
    return resolve_candidate_snapshot(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project=project if project is not None else _project(),
        edit_version=ProjectEditVersion(
            "session-1", "project-1", "sequence-1", "timeline-1", revision
        ),
    )


def _candidate_context(project: Project | None = None) -> AiCandidateContext:
    snapshot = _snapshot(project)
    target = resolve_candidate_target(
        snapshot, scope=AiAssetContextScope.PROJECT
    )
    return build_candidate_request_context(
        target=target, scope=AiAssetContextScope.PROJECT
    )


def _asset_context(project: Project | None = None):
    return build_asset_context_snapshot(
        AiAssetContextScope.PROJECT,
        project=project if project is not None else _project(),
    )


def test_candidate_context_is_one_system_turn_and_user_text_is_unchanged() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("Plan.",))
    )
    context = _candidate_context()
    owner.send("Make a 30 second cut.", asset_context=context)
    _wait(recording, "the finished candidate request")

    request = provider.requests[-1]
    assert request.messages[0].role is AiChatRole.SYSTEM
    assert request.messages[0].content == (
        f"{ASSISTANT_IDENTITY}\n\n{context.prompt}"
    )
    assert request.messages[-1].role is AiChatRole.USER
    assert request.messages[-1].content == "Make a 30 second cut."
    assert owner.messages[-1].state is AiMessageState.FINISHED


def test_candidate_and_asset_contexts_do_not_share_provider_history() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("Answer.",))
    )
    asset_context = _asset_context()
    candidate_context = _candidate_context()
    assert asset_context is not None
    assert asset_context.epoch != candidate_context.epoch

    owner.send("Read only question.", asset_context=asset_context)
    _wait(recording, "the read-only answer")
    recording.reset()

    owner.send("Make a rough cut.", asset_context=candidate_context)
    _wait(recording, "the candidate answer")

    request = provider.requests[-1]
    assert [message.role for message in request.messages] == [
        AiChatRole.SYSTEM,
        AiChatRole.USER,
    ]
    assert request.messages[0].content == (
        f"{ASSISTANT_IDENTITY}\n\n{candidate_context.prompt}"
    )
    assert request.messages[0].content.endswith(candidate_context.prompt)
    # The identity comes first, but the closed rough-cut format still follows
    # it unchanged: the general description never replaces the strict schema.
    assert request.messages[0].content.index(
        "Reply with exactly one ```json fenced block"
    ) > len(ASSISTANT_IDENTITY)
    assert request.messages[1].content == "Make a rough cut."


def test_retry_reuses_the_frozen_candidate_context() -> None:
    provider = FakeChatProvider(
        FakeChatScript(
            deltas=(),
            failure=provider_failure(AiFailureCode.NETWORK, "offline"),
        )
    )
    recording = _Recording()
    owner = AiConversationOwner(
        provider_factory=lambda: provider,
        emit=recording.emit,
    )
    context = _candidate_context()
    owner.send("Make a rough cut.", asset_context=context)
    _wait(recording, "the failed candidate request")

    assert owner.can_retry is True
    assert owner.retry_context is context
    provider.script = FakeChatScript(deltas=("Plan.",))
    recording.reset()
    owner.retry()
    _wait(recording, "the retried candidate request")

    request = provider.requests[-1]
    assert request.messages[0].content == (
        f"{ASSISTANT_IDENTITY}\n\n{context.prompt}"
    )
    assert owner.retry_context is None
    owner.close()


def _filled_project() -> Project:
    """The same project after one applied rough cut: a non-empty Timeline."""

    import json

    project = _project()
    snapshot = _snapshot(project)
    target = resolve_candidate_target(
        snapshot, scope=AiAssetContextScope.PROJECT
    )
    context = build_candidate_request_context(
        target=target, scope=AiAssetContextScope.PROJECT
    )
    document = {
        "schema": "movix.ai.rough-cut.v1",
        "segments": [
            {
                "asset_id": "asset-1",
                "stream_id": "stream-v",
                "source_in_seconds": "0",
                "source_out_seconds": "4",
                "audio": "original",
            }
        ],
        "assumptions": [],
        "unsupported": [],
    }
    plan = parse_candidate_response(
        "```json\n" + json.dumps(document) + "\n```",
        context=context,
        project=project,
        request_id="request-1",
    )
    return candidate_preview_project(plan, project=project)


def _incremental_context() -> AiIncrementalContext:
    project = _filled_project()
    target = resolve_incremental_target(
        _snapshot(project), scope=AiAssetContextScope.PROJECT
    )
    return build_incremental_request_context(
        target=target, scope=AiAssetContextScope.PROJECT
    )


def test_incremental_context_is_one_system_turn_of_its_own_kind() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("Edit.",))
    )
    context = _incremental_context()
    owner.send("Remove the first clip.", asset_context=context)
    _wait(recording, "the finished incremental request")

    request = provider.requests[-1]
    assert request.messages[0].role is AiChatRole.SYSTEM
    assert request.messages[0].content == (
        f"{ASSISTANT_IDENTITY}\n\n{context.prompt}"
    )
    assert request.messages[-1].content == "Remove the first clip."
    # A rough cut and an incremental edit are different authorizations, so
    # neither can be carried into the other's provider history.
    assert context.epoch != _candidate_context().epoch
    owner.close()


def test_retry_reuses_the_frozen_incremental_context() -> None:
    provider = FakeChatProvider(
        FakeChatScript(
            deltas=(),
            failure=provider_failure(AiFailureCode.NETWORK, "offline"),
        )
    )
    recording = _Recording()
    owner = AiConversationOwner(
        provider_factory=lambda: provider,
        emit=recording.emit,
    )
    context = _incremental_context()
    owner.send("Remove the first clip.", asset_context=context)
    _wait(recording, "the failed incremental request")

    assert owner.retry_context is context
    provider.script = FakeChatScript(deltas=("Edit.",))
    recording.reset()
    owner.retry()
    _wait(recording, "the retried incremental request")
    request = provider.requests[-1]
    assert request.messages[0].content == (
        f"{ASSISTANT_IDENTITY}\n\n{context.prompt}"
    )
    owner.close()
