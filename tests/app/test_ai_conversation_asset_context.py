"""Provider history of the AI conversation follows the authorized context.

The Assistant may attach a frozen, user-authorized, read-only Asset context to
one request. These tests pin the runtime rules that keep that authorization
honest:

* the frozen context is one system turn and the user's message stays theirs;
* only turns of the same authorization epoch reach the provider, so withdrawing
  or changing the scope never re-sends earlier Asset metadata through history;
* retry re-sends the context captured with the failed request, never the
  current Workspace;
* the context value itself is never mutated by the runtime.
"""

from __future__ import annotations

import threading

import pytest

from movix.app._ai_asset_context import (
    AiAssetContextScope,
    build_asset_context_snapshot,
)
from movix.app._ai_assistant_identity import ASSISTANT_IDENTITY
from movix.app._ai_conversation import (
    AiConversationOwner,
    AiMessageRole,
    AiMessageState,
)
from movix.app._ai_provider import (
    AiChatRole,
    AiStreamEvent,
)
from movix.app._ai_provider_fakes import (
    FakeChatProvider,
    FakeChatScript,
    provider_failure,
)
from movix.core import AssetUserMetadata

from tests.app.test_ai_asset_context import _project

_WAIT_SECONDS = 10.0


class _Recording:
    def __init__(self) -> None:
        self.events: list[AiStreamEvent] = []
        self.terminal = threading.Event()
        self._lock = threading.Lock()

    def emit(self, event: AiStreamEvent) -> None:
        with self._lock:
            self.events.append(event)
            if event.is_terminal:
                self.terminal.set()

    def reset(self) -> None:
        with self._lock:
            self.events.clear()
            self.terminal.clear()


def _owner(
    script: FakeChatScript | None = None,
) -> tuple[AiConversationOwner, FakeChatProvider, _Recording]:
    provider = FakeChatProvider(script)
    recording = _Recording()
    owner = AiConversationOwner(
        provider_factory=lambda: provider,
        emit=recording.emit,
    )
    return owner, provider, recording


def _wait(recording: _Recording, description: str) -> None:
    assert recording.terminal.wait(_WAIT_SECONDS), (
        f"timed out waiting for {description}"
    )


def _context(project=None, *, asset_ids=("asset-00",)):
    return build_asset_context_snapshot(
        AiAssetContextScope.SELECTION,
        project=_project(assets=2) if project is None else project,
        selected_asset_ids=asset_ids,
    )


def test_context_is_one_system_turn_and_user_text_is_unchanged() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("A plan.",))
    )
    snapshot = _context()
    assert snapshot is not None

    owner.send("Make a 30 second cut.", asset_context=snapshot)
    _wait(recording, "the finished context request")

    request = provider.requests[-1]
    assert request.messages[0].role is AiChatRole.SYSTEM
    assert request.messages[0].content == (
        f"{ASSISTANT_IDENTITY}\n\n{snapshot.prompt}"
    )
    assert request.messages[-1].role is AiChatRole.USER
    assert request.messages[-1].content == "Make a 30 second cut."
    assert [message.role for message in owner.messages] == [
        AiMessageRole.USER,
        AiMessageRole.ASSISTANT,
    ]
    assert owner.messages[1].state is AiMessageState.FINISHED


def test_same_authorization_keeps_history() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("First answer.",))
    )
    project = _project(assets=2)
    first = _context(project)
    second = _context(project)
    assert first is not None and second is not None
    assert first.epoch == second.epoch

    owner.send("First question.", asset_context=first)
    _wait(recording, "the first answer")
    recording.reset()
    owner.send("Second question.", asset_context=second)
    _wait(recording, "the second answer")

    request = provider.requests[-1]
    roles = [message.role for message in request.messages]
    assert roles == [
        AiChatRole.SYSTEM,
        AiChatRole.USER,
        AiChatRole.ASSISTANT,
        AiChatRole.USER,
    ]
    assert request.messages[1].content == "First question."
    assert request.messages[2].content == "First answer."
    assert request.messages[3].content == "Second question."


def test_withdrawing_the_context_drops_earlier_asset_turns() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("Context answer.",))
    )
    snapshot = _context()
    assert snapshot is not None

    owner.send("Use these assets.", asset_context=snapshot)
    _wait(recording, "the context answer")
    recording.reset()

    owner.send("No assets this time.", asset_context=None)
    _wait(recording, "the plain answer")

    request = provider.requests[-1]
    assert [message.role for message in request.messages] == [
        AiChatRole.SYSTEM,
        AiChatRole.USER,
    ]
    assert request.messages[0].content == ASSISTANT_IDENTITY
    assert request.messages[1].content == "No assets this time."
    joined = "\n".join(
        message.content for message in request.messages
    )
    assert "asset-00" not in joined
    assert snapshot.prompt not in joined


def test_plain_chat_keeps_its_own_history() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("Plain answer.",))
    )
    owner.send("First plain question.")
    _wait(recording, "the first plain answer")
    recording.reset()
    owner.send("Second plain question.")
    _wait(recording, "the second plain answer")

    request = provider.requests[-1]
    assert [message.role for message in request.messages] == [
        AiChatRole.SYSTEM,
        AiChatRole.USER,
        AiChatRole.ASSISTANT,
        AiChatRole.USER,
    ]
    assert request.messages[0].content == ASSISTANT_IDENTITY


def test_changing_the_authorized_assets_starts_a_new_epoch() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("First answer.",))
    )
    project = _project(assets=2)
    narrow = _context(project, asset_ids=("asset-00",))
    wide = _context(project, asset_ids=("asset-00", "asset-01"))
    assert narrow is not None and wide is not None

    owner.send("Narrow question.", asset_context=narrow)
    _wait(recording, "the narrow answer")
    recording.reset()
    owner.send("Wide question.", asset_context=wide)
    _wait(recording, "the wide answer")

    request = provider.requests[-1]
    assert [message.role for message in request.messages] == [
        AiChatRole.SYSTEM,
        AiChatRole.USER,
    ]
    assert request.messages[0].content == (
        f"{ASSISTANT_IDENTITY}\n\n{wide.prompt}"
    )
    assert "Narrow question." not in request.messages[0].content


def test_retry_reuses_the_frozen_context_not_current_workspace() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(
            deltas=(),
            failure=provider_failure(),
        )
    )
    project = _project(assets=2)
    original = _context(project, asset_ids=("asset-00",))
    assert original is not None

    owner.send("Plan with this asset.", asset_context=original)
    _wait(recording, "the failed context request")
    assert owner.can_retry is True

    # The user selects a different asset afterwards. The runtime has no access
    # to that selection, and retry must keep the authorized snapshot anyway.
    changed = _context(project, asset_ids=("asset-01",))
    assert changed is not None
    assert changed.epoch != original.epoch
    project.set_asset_user_metadata(
        "asset-00",
        AssetUserMetadata(display_name="Renamed after failure"),
    )

    provider.script = FakeChatScript(deltas=("Recovered.",))
    recording.reset()
    first_request_id = provider.requests[-1].request_id
    owner.retry()
    _wait(recording, "the recovered context request")

    request = provider.requests[-1]
    assert request.request_id != first_request_id
    assert request.messages[0].role is AiChatRole.SYSTEM
    assert request.messages[0].content == (
        f"{ASSISTANT_IDENTITY}\n\n{original.prompt}"
    )
    assert "Renamed after failure" not in request.messages[0].content
    assert owner.messages[-1].text == "Recovered."


def test_context_snapshot_is_not_mutated_by_the_runtime() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("Answer.",))
    )
    snapshot = _context()
    assert snapshot is not None
    prompt_before = snapshot.prompt
    epoch_before = snapshot.epoch
    assets_before = snapshot.assets

    owner.send("Question.", asset_context=snapshot)
    _wait(recording, "the answer")

    assert snapshot.prompt == prompt_before
    assert snapshot.epoch == epoch_before
    assert snapshot.assets == assets_before
    assert provider.requests[-1].messages[0].content == (
        f"{ASSISTANT_IDENTITY}\n\n{prompt_before}"
    )


def test_unsupported_context_value_is_rejected_before_any_message() -> None:
    owner, _provider, _recording = _owner()
    with pytest.raises(TypeError):
        owner.send("Question.", asset_context={"asset_ids": ["asset-00"]})
    assert owner.messages == ()
    assert owner.can_send is True


def test_finished_turns_of_another_epoch_are_never_resent() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("Context answer.",))
    )
    snapshot = _context()
    assert snapshot is not None
    owner.send("Context question.", asset_context=snapshot)
    _wait(recording, "the context answer")
    recording.reset()

    owner.send("Plain question.", asset_context=None)
    _wait(recording, "the plain answer")
    recording.reset()

    # Re-authorizing the same scope later is a new decision; it may carry the
    # turns authorized under that same epoch, never the plain-chat turn text.
    owner.send("Context again.", asset_context=snapshot)
    _wait(recording, "the re-authorized answer")
    request = provider.requests[-1]
    user_turns = [
        message.content
        for message in request.messages
        if message.role is AiChatRole.USER
    ]
    assert user_turns == ["Context question.", "Context again."]
    joined = "\n".join(message.content for message in request.messages)
    assert "Plain question." not in joined
    assert "Plain answer." not in joined


def test_cancelled_context_request_is_not_retryable() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(
            deltas=("Slow",),
            honour_cancel=False,
            delta_delay_seconds=0.2,
        )
    )
    snapshot = _context()
    assert snapshot is not None
    owner.send("Cancel this.", asset_context=snapshot)
    assert owner.cancel() is True
    assert owner.can_retry is False
    assert owner.messages[-1].state is AiMessageState.CANCELLED
    assert provider.requests[-1].messages[0].role is AiChatRole.SYSTEM
    # The frozen value stays available for a new, explicitly authorized send.
    assert snapshot.asset_count == 1


def test_retry_context_exposes_the_failed_requests_frozen_snapshot() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=(), failure=provider_failure())
    )
    snapshot = _context()
    assert snapshot is not None
    assert owner.retry_context is None

    owner.send("Fail with context.", asset_context=snapshot)
    _wait(recording, "the failed context request")

    assert owner.can_retry is True
    assert owner.retry_context is snapshot

    provider.script = FakeChatScript(deltas=("Recovered.",))
    recording.reset()
    owner.retry()
    _wait(recording, "the recovered request")
    assert owner.can_retry is False
    assert owner.retry_context is None


def test_retry_context_is_none_for_a_message_only_failure() -> None:
    owner, _provider, recording = _owner(
        FakeChatScript(deltas=(), failure=provider_failure())
    )
    owner.send("Fail without context.")
    _wait(recording, "the failed plain request")

    assert owner.can_retry is True
    assert owner.retry_context is None


def test_new_send_after_failure_replaces_the_retry_context() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=(), failure=provider_failure())
    )
    first = _context(asset_ids=("asset-00",))
    second = _context(asset_ids=("asset-01",))
    assert first is not None and second is not None

    owner.send("First.", asset_context=first)
    _wait(recording, "the first failure")
    assert owner.retry_context is first

    provider.script = FakeChatScript(deltas=("Second answer.",))
    recording.reset()
    owner.send("Second.", asset_context=second)
    _wait(recording, "the second answer")

    # A new Send is a new authorization; it never leaves the old frozen
    # snapshot addressable as the pending retry.
    assert owner.can_retry is False
    assert owner.retry_context is None
