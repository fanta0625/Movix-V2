"""Every request carries the fixed Movix Assistant identity.

The Assistant used to sound like a general-purpose model in plain chat because
a request without an authorized Asset context had no system turn at all. These
tests pin the fix at the only place that matters: the messages a provider
actually receives.

* plain chat carries the Movix identity, capability and honesty statement;
* an authorized Asset context is composed after that statement, unchanged;
* withdrawing or changing the scope never re-sends earlier assets or answers;
* retry re-sends the same identity with the frozen context of the attempt.
"""

from __future__ import annotations

import pytest

from movix.app._ai_asset_context import (
    AiAssetContextScope,
    build_asset_context_snapshot,
)
from movix.app._ai_assistant_identity import (
    ASSISTANT_IDENTITY,
    compose_assistant_system_prompt,
)
from movix.app._ai_provider import AiChatRole
from movix.app._ai_provider_fakes import FakeChatScript, provider_failure

from tests.app.test_ai_asset_context import _project
from tests.app.test_ai_conversation_asset_context import (
    _context,
    _owner,
    _wait,
)


def _system_turns(request) -> list[str]:
    return [
        message.content
        for message in request.messages
        if message.role is AiChatRole.SYSTEM
    ]


def test_plain_chat_actually_sends_the_movix_identity() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("I can help with the cut.",))
    )

    owner.send("What can you do?")

    _wait(recording, "the plain answer")
    request = provider.requests[-1]
    assert [message.role for message in request.messages] == [
        AiChatRole.SYSTEM,
        AiChatRole.USER,
    ]
    assert _system_turns(request) == [ASSISTANT_IDENTITY]
    assert request.messages[1].content == "What can you do?"
    # The runtime's own message list never shows prompt text to the user.
    assert owner.messages[0].text == "What can you do?"


@pytest.mark.parametrize(
    "anchor",
    (
        "the assistant embedded in Movix",
        "not tools you can call",
        "read the read-only Asset metadata",
        "Rough cut",
        "Chat mode",
        "Edit mode",
        "generating the cut plan",
        "you must never claim that a cut was made",
        "undoable edit",
        "representative frames",
        "Frame analysis is a separate authorization from metadata chat",
        "transcribing or understanding audio",
        "Do not answer with generic model capabilities",
        "do not repeat this capability description",
        "no names, durations, resolutions, tags or notes",
    ),
)
def test_identity_states_the_current_capability_and_its_limits(
    anchor: str,
) -> None:
    assert anchor in ASSISTANT_IDENTITY


def test_plain_chat_keeps_one_identity_turn_across_messages() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("First answer.",))
    )

    owner.send("First question.")
    _wait(recording, "the first answer")
    recording.reset()
    owner.send("Second question.")
    _wait(recording, "the second answer")

    request = provider.requests[-1]
    assert [message.role for message in request.messages] == [
        AiChatRole.SYSTEM,
        AiChatRole.USER,
        AiChatRole.ASSISTANT,
        AiChatRole.USER,
    ]
    # One identity turn, not one per message.
    assert _system_turns(request) == [ASSISTANT_IDENTITY]
    assert [
        message.content for message in request.messages[1:]
    ] == ["First question.", "First answer.", "Second question."]


def test_asset_chat_composes_the_identity_with_the_frozen_context() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("A read-only plan.",))
    )
    project = _project(assets=2)
    snapshot = _context(project)
    assert snapshot is not None

    owner.send("Plan with these assets.", asset_context=snapshot)
    _wait(recording, "the context answer")

    request = provider.requests[-1]
    assert [message.role for message in request.messages] == [
        AiChatRole.SYSTEM,
        AiChatRole.USER,
    ]
    system_prompt = _system_turns(request)[0]
    assert system_prompt == f"{ASSISTANT_IDENTITY}\n\n{snapshot.prompt}"
    # The authorized payload still reaches the provider verbatim.
    assert snapshot.prompt in system_prompt
    assert "AUTHORIZED ASSET CONTEXT (JSON" in system_prompt
    assert request.messages[1].content == "Plan with these assets."


def test_withdrawing_the_scope_keeps_only_the_identity() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("Asset answer.",))
    )
    snapshot = _context(_project(assets=2))
    assert snapshot is not None

    owner.send("Use these assets.", asset_context=snapshot)
    _wait(recording, "the asset answer")
    recording.reset()
    owner.send("What can you do?", asset_context=None)
    _wait(recording, "the plain answer")

    request = provider.requests[-1]
    assert _system_turns(request) == [ASSISTANT_IDENTITY]
    joined = "\n".join(message.content for message in request.messages)
    assert "asset-00" not in joined
    assert "Asset answer." not in joined
    assert snapshot.prompt not in joined


def test_plain_retry_sends_the_identity_again() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=(), failure=provider_failure())
    )
    owner.send("Retry me")
    _wait(recording, "the failed request")
    assert owner.can_retry is True

    provider.script = FakeChatScript(deltas=("Recovered.",))
    recording.reset()
    owner.retry()
    _wait(recording, "the retried request")

    request = provider.requests[-1]
    assert _system_turns(request) == [ASSISTANT_IDENTITY]
    assert [
        message.content for message in request.messages[1:]
    ] == ["Retry me"]


def test_retry_keeps_the_identity_and_the_frozen_asset_context() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=(), failure=provider_failure())
    )
    snapshot = _context(_project(assets=2))
    assert snapshot is not None

    owner.send("Plan again.", asset_context=snapshot)
    _wait(recording, "the failed request")
    provider.script = FakeChatScript(deltas=("Recovered.",))
    recording.reset()
    owner.retry()
    _wait(recording, "the retried request")

    request = provider.requests[-1]
    assert _system_turns(request) == [
        f"{ASSISTANT_IDENTITY}\n\n{snapshot.prompt}"
    ]
    assert request.messages[1].content == "Plan again."


def test_composition_only_adds_a_blank_line_before_a_context() -> None:
    assert compose_assistant_system_prompt() == ASSISTANT_IDENTITY
    assert (
        compose_assistant_system_prompt("CONTEXT") ==
        f"{ASSISTANT_IDENTITY}\n\nCONTEXT"
    )
    with pytest.raises(TypeError):
        compose_assistant_system_prompt("")


def test_identity_does_not_change_the_authorization_epoch() -> None:
    # The identity is constant product text, not part of what the user
    # authorized: it must not create a new epoch by itself.
    project = _project(assets=2)
    first = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT, project=project
    )
    second = build_asset_context_snapshot(
        AiAssetContextScope.PROJECT, project=project
    )
    assert first is not None and second is not None
    assert first.epoch == second.epoch


def test_identity_and_both_explicit_entries_share_one_statement() -> None:
    """Captured provider requests prove the statement is what is really sent.

    A plain message and an incremental timeline-edit request must carry the
    same fixed identity (so the model never learns a second capability story),
    and that statement must describe the explicit Suggest edits loop with its
    review, isolated preview, single undoable Apply and its limits.
    """

    from tests.app.test_ai_conversation_candidate_context import (
        _incremental_context,
    )

    owner, provider, recording = _owner(
        FakeChatScript(deltas=("Answer.",))
    )
    owner.send("What can you do?")
    _wait(recording, "the plain answer")
    plain_system = _system_turns(provider.requests[-1])[0]

    context = _incremental_context()
    recording.reset()
    owner.send("Remove the first clip.", asset_context=context)
    _wait(recording, "the incremental answer")
    incremental_system = _system_turns(provider.requests[-1])[0]

    # One identity, composed the same way in both requests.
    assert plain_system == ASSISTANT_IDENTITY
    assert incremental_system == f"{ASSISTANT_IDENTITY}\n\n{context.prompt}"
    assert incremental_system.startswith(ASSISTANT_IDENTITY)

    for request_system in (plain_system, incremental_system):
        assert "Suggest edits" in request_system
        assert "timeline that already has content" in request_system
        assert "one undoable edit" in request_system
        assert "review" in request_system
        assert "previewed in isolation" in request_system
        # Unsupported operations stay named instead of implied.
        assert "reordering a whole timeline" in request_system
        assert "cross-track or cross-sequence" in request_system
        assert "accepting only part of a plan" in request_system
        assert "automatic export" in request_system
    # The plain request still carries no timeline facts at all: only the
    # explicit entry adds the authorized structure after the same statement.
    assert "record_start_seconds" not in plain_system
    assert "record_start_seconds" in incremental_system
    owner.close()
