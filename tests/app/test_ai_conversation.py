"""Private AI conversation runtime: lifecycle, cancel, retry and isolation."""

from __future__ import annotations

import threading

import pytest

from movix.app._ai_assistant_identity import ASSISTANT_IDENTITY
from movix.app._ai_conversation import (
    AiConnectionTestOwner,
    AiConversationError,
    AiConversationErrorCode,
    AiConversationOwner,
    AiMessageRole,
    AiMessageState,
)
from movix.app._ai_provider import (
    AiChatRole,
    AiFailure,
    AiFailureCode,
    AiProviderFailure,
    AiStreamEvent,
    AiStreamEventKind,
    AiUsage,
)
from movix.app._ai_provider_fakes import (
    FakeChatProvider,
    FakeChatScript,
    provider_failure,
)

_WAIT_SECONDS = 10.0


def _wait(event: threading.Event, description: str) -> None:
    assert event.wait(_WAIT_SECONDS), f"timed out waiting for {description}"


class _Recording:
    """Keep every emitted event and signal one terminal state."""

    def __init__(self) -> None:
        self.events: list[AiStreamEvent] = []
        self.terminal = threading.Event()
        self._lock = threading.Lock()

    def emit(self, event: AiStreamEvent) -> None:
        with self._lock:
            self.events.append(event)
            if event.is_terminal:
                self.terminal.set()

    @property
    def kinds(self) -> list[AiStreamEventKind]:
        with self._lock:
            return [event.kind for event in self.events]

    def terminal_events(self) -> list[AiStreamEvent]:
        with self._lock:
            return [event for event in self.events if event.is_terminal]

    def reset(self) -> None:
        with self._lock:
            self.events.clear()
            self.terminal.clear()


def _owner(
    script: FakeChatScript | None = None,
    *,
    provider_factory=None,
) -> tuple[AiConversationOwner, FakeChatProvider, _Recording]:
    provider = FakeChatProvider(script)
    recording = _Recording()
    factory = (
        (lambda: provider) if provider_factory is None else provider_factory
    )
    owner = AiConversationOwner(provider_factory=factory, emit=recording.emit)
    return owner, provider, recording


def test_streamed_deltas_merge_into_one_finished_message() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(
            deltas=("Hello", ", ", "world"),
            usage=AiUsage(prompt_tokens=7, completion_tokens=3),
        )
    )
    request_id = owner.send("  Plan a teaser.  ")
    _wait(recording.terminal, "the finished event")

    assert recording.kinds == [
        AiStreamEventKind.REQUEST_STARTED,
        AiStreamEventKind.TEXT_DELTA,
        AiStreamEventKind.TEXT_DELTA,
        AiStreamEventKind.TEXT_DELTA,
        AiStreamEventKind.USAGE_UPDATED,
        AiStreamEventKind.REQUEST_FINISHED,
    ]
    messages = owner.messages
    assert [message.role for message in messages] == [
        AiMessageRole.USER,
        AiMessageRole.ASSISTANT,
    ]
    assert messages[0].text == "Plan a teaser."
    assert messages[1].text == "Hello, world"
    assert messages[1].state is AiMessageState.FINISHED
    assert messages[1].request_id == request_id
    assert messages[1].failure is None
    assert owner.can_send is True
    assert owner.can_cancel is False
    assert owner.can_retry is False
    assert owner.usage == AiUsage(prompt_tokens=7, completion_tokens=3)
    assert provider.requests[-1].messages[0].role is AiChatRole.SYSTEM
    assert provider.requests[-1].messages[0].content == ASSISTANT_IDENTITY
    assert provider.requests[-1].messages[1].content == "Plan a teaser."
    conversation_id = provider.requests[-1].conversation_id
    assert conversation_id
    recording.reset()
    owner.send("Make it shorter.")
    _wait(recording.terminal, "the second finished event")
    assert provider.requests[-1].conversation_id == conversation_id


def test_cancel_withdraws_acceptance_and_drops_late_deltas() -> None:
    script = FakeChatScript(
        deltas=("first",),
        honour_cancel=False,
        delta_delay_seconds=0.05,
        late_deltas_after_cancel=3,
    )
    owner, provider, recording = _owner(script)
    owner.send("Cancel me")
    _wait(script.started, "the provider to start")
    assert owner.can_cancel is True
    assert owner.cancel() is True
    _wait(recording.terminal, "the cancelled event")
    _wait(script.finished, "the provider to stop")
    recording.terminal.set()  # a late terminal must not satisfy a new wait

    messages = owner.messages
    assert messages[-1].state is AiMessageState.CANCELLED
    assert messages[-1].text == ""
    assert recording.terminal_events() == [
        recording.events[-1],
    ] or len(recording.terminal_events()) == 1
    assert recording.kinds[-1] is AiStreamEventKind.REQUEST_CANCELLED
    assert owner.cancel() is False
    # Nothing after the cancellation changed the projected message.
    text_after_cancel = messages[-1].text
    assert owner.messages[-1].text == text_after_cancel
    assert len(provider.requests) == 1


def test_late_finished_event_never_creates_a_second_terminal_state() -> None:
    script = FakeChatScript(
        deltas=(),
        honour_cancel=False,
        start_delay_seconds=0.05,
        emit_terminal=True,
    )
    owner, provider, recording = _owner(script)
    owner.send("Slow answer")
    assert owner.cancel() is True
    _wait(script.finished, "the provider to stop")
    _wait(recording.terminal, "the cancelled event")

    assert len(recording.terminal_events()) == 1
    assert recording.terminal_events()[0].kind is (
        AiStreamEventKind.REQUEST_CANCELLED
    )
    assert owner.messages[-1].state is AiMessageState.CANCELLED
    assert owner.messages[-1].failure is None
    assert owner.can_retry is False


def test_provider_without_a_terminal_event_fails_and_keeps_the_text() -> None:
    owner, provider, recording = _owner(
        FakeChatScript(deltas=("partial",), emit_terminal=False)
    )
    owner.send("Finish silently")
    _wait(recording.terminal, "the runtime to close the request")

    assert recording.terminal_events()[0].kind is (
        AiStreamEventKind.REQUEST_FAILED
    )
    failure = recording.terminal_events()[0].failure
    assert failure is not None
    assert failure.code is AiFailureCode.INVALID_RESPONSE
    # The text that already arrived stays visible, and the request is retryable
    # instead of being reported as a finished answer.
    assert owner.messages[-1].state is AiMessageState.FAILED
    assert owner.messages[-1].text == "partial"
    assert owner.can_retry is True

    provider.script = FakeChatScript(deltas=("complete",))
    recording.reset()
    provider.script.finished.clear()
    owner.retry()
    _wait(recording.terminal, "the retried request")
    assert recording.terminal_events()[0].kind is (
        AiStreamEventKind.REQUEST_FINISHED
    )
    assert owner.messages[-1].text == "complete"


def test_provider_exception_becomes_a_typed_failure() -> None:
    class _BrokenProvider:
        def stream(self, request, *, emit, is_cancelled):
            emit(
                AiStreamEvent(
                    AiStreamEventKind.REQUEST_STARTED,
                    request.request_id,
                )
            )
            raise RuntimeError("adapter defect")

        def probe(self, *, timeout_seconds):
            raise AssertionError("not used")

    owner, _provider, recording = _owner(
        provider_factory=lambda: _BrokenProvider()
    )
    owner.send("Break")
    _wait(recording.terminal, "the failed event")

    failure = recording.terminal_events()[0].failure
    assert failure is not None
    assert failure.code is AiFailureCode.PROVIDER
    assert "RuntimeError" in failure.message
    assert owner.messages[-1].state is AiMessageState.FAILED
    assert owner.can_retry is True


def test_second_terminal_event_for_one_request_is_dropped() -> None:
    class _DoubleTerminalProvider:
        def stream(self, request, *, emit, is_cancelled):
            emit(
                AiStreamEvent(
                    AiStreamEventKind.REQUEST_STARTED,
                    request.request_id,
                )
            )
            emit(
                AiStreamEvent(
                    AiStreamEventKind.TEXT_DELTA,
                    request.request_id,
                    text="once",
                )
            )
            emit(
                AiStreamEvent(
                    AiStreamEventKind.REQUEST_FINISHED,
                    request.request_id,
                )
            )
            emit(
                AiStreamEvent(
                    AiStreamEventKind.REQUEST_FAILED,
                    request.request_id,
                    failure=provider_failure(AiFailureCode.NETWORK),
                )
            )

        def probe(self, *, timeout_seconds):
            raise AssertionError("not used")

    owner, _provider, recording = _owner(
        provider_factory=lambda: _DoubleTerminalProvider()
    )
    owner.send("Twice")
    _wait(recording.terminal, "the first terminal event")
    recording.terminal.wait(0.2)

    assert len(recording.terminal_events()) == 1
    assert recording.terminal_events()[0].kind is (
        AiStreamEventKind.REQUEST_FINISHED
    )
    assert owner.messages[-1].text == "once"
    assert owner.messages[-1].state is AiMessageState.FINISHED


def test_retry_after_failure_reuses_the_turn_and_a_new_request_id() -> None:
    script = FakeChatScript(
        deltas=(),
        failure=provider_failure(AiFailureCode.NETWORK, "offline"),
    )
    owner, provider, recording = _owner(script)
    first_id = owner.send("Retry me")
    _wait(recording.terminal, "the failed event")
    assert owner.messages[-1].state is AiMessageState.FAILED
    first_failure = owner.messages[-1].failure
    assert first_failure is not None
    assert first_failure.code is AiFailureCode.NETWORK

    recording.reset()
    script.failure = None
    script.deltas = ("recovered",)
    second_id = owner.retry()
    _wait(recording.terminal, "the retried event")

    assert second_id != first_id
    messages = owner.messages
    assert len(messages) == 2
    assert messages[0].text == "Retry me"
    assert messages[1].state is AiMessageState.FINISHED
    assert messages[1].text == "recovered"
    # The retried request carries the conversation once, not twice.
    assert [message.content for message in provider.requests[-1].messages] == [
        ASSISTANT_IDENTITY,
        "Retry me",
    ]


def test_empty_message_busy_and_nothing_to_retry_are_typed_rejections() -> None:
    script = FakeChatScript(
        deltas=("a",),
        honour_cancel=False,
        delta_delay_seconds=0.05,
    )
    owner, _provider, recording = _owner(script)
    with pytest.raises(AiConversationError) as empty:
        owner.send("   ")
    assert empty.value.code is AiConversationErrorCode.EMPTY_MESSAGE
    with pytest.raises(AiConversationError) as nothing:
        owner.retry()
    assert nothing.value.code is AiConversationErrorCode.NOTHING_TO_RETRY

    owner.send("hold")
    with pytest.raises(AiConversationError) as busy:
        owner.send("again")
    assert busy.value.code is AiConversationErrorCode.BUSY
    assert owner.cancel() is True
    _wait(recording.terminal, "the cancelled event")
    assert len(owner.messages) == 2


def test_unavailable_provider_keeps_the_message_list_untouched() -> None:
    def unavailable():
        raise AiProviderFailure(
            AiFailure(AiFailureCode.MISSING_API_KEY, "no key")
        )

    owner, _provider, recording = _owner(provider_factory=unavailable)
    with pytest.raises(AiConversationError) as rejected:
        owner.send("hello")
    assert rejected.value.code is (
        AiConversationErrorCode.PROVIDER_UNAVAILABLE
    )
    assert rejected.value.failure is not None
    assert rejected.value.failure.code is AiFailureCode.MISSING_API_KEY
    assert owner.messages == ()
    assert recording.events == []


def test_close_drops_every_later_event_and_rejects_new_sends() -> None:
    script = FakeChatScript(
        deltas=("partial",),
        honour_cancel=False,
        delta_delay_seconds=0.05,
        late_deltas_after_cancel=2,
    )
    owner, provider, recording = _owner(script)
    owner.send("Close me")
    _wait(script.started, "the provider to start")
    owner.close()
    text_at_close = owner.messages[-1].text
    _wait(script.finished, "the provider to stop")
    # A closed conversation never publishes a terminal state and never lets a
    # late delta change the message the closing tab owned.
    assert recording.terminal_events() == []
    assert owner.messages[-1].text == text_at_close
    assert owner.closed is True
    assert owner.messages[-1].state is AiMessageState.CANCELLED
    with pytest.raises(AiConversationError) as closed:
        owner.send("after close")
    assert closed.value.code is AiConversationErrorCode.CLOSED
    owner.close()
    assert len(provider.requests) == 1


def test_history_keeps_user_turns_and_finished_answers_only() -> None:
    scripts: list[FakeChatScript] = [
        FakeChatScript(deltas=("keep",)),
        FakeChatScript(deltas=(), failure=provider_failure()),
        FakeChatScript(
            deltas=("partial",),
            honour_cancel=False,
            delta_delay_seconds=0.05,
        ),
    ]
    pending: list[FakeChatProvider] = []

    def factory():
        provider = FakeChatProvider(scripts[len(pending)])
        pending.append(provider)
        return provider

    owner, _provider, recording = _owner(provider_factory=factory)
    owner.send("first")
    _wait(recording.terminal, "the first answer")
    recording.reset()
    owner.send("second")
    _wait(recording.terminal, "the failed answer")
    script = scripts[2]
    script.started = threading.Event()
    recording.reset()
    owner.send("third")
    _wait(script.started, "the third provider to start")
    owner.cancel()
    _wait(recording.terminal, "the cancellation")

    # The cancelled answer never reaches the next request: the history keeps
    # user turns and finished answers only.
    assert [
        message.content for message in pending[-1].requests[-1].messages
    ] == [ASSISTANT_IDENTITY, "first", "keep", "second", "third"]
    assert [
        (message.role, message.text, message.state)
        for message in owner.messages
    ][-2:] == [
        (AiMessageRole.USER, "third", None),
        (AiMessageRole.ASSISTANT, "", AiMessageState.CANCELLED),
    ]


def test_connection_test_reports_once_and_drops_superseded_results() -> None:
    results: list[AiFailure | None] = []
    gate = threading.Event()
    outcome: list[AiFailure | None] = [None]

    def tester() -> AiFailure | None:
        gate.wait(_WAIT_SECONDS)
        return outcome[0]

    owner = AiConnectionTestOwner(tester=tester, emit=results.append)
    assert owner.start() is True
    assert owner.start() is False
    gate.set()
    _wait_event(lambda: results != [], "the probe result")
    assert results == [None]
    assert owner.running is False

    results.clear()
    gate.clear()
    outcome[0] = AiFailure(AiFailureCode.AUTHENTICATION, "rejected")
    assert owner.start() is True
    owner.cancel()
    gate.set()
    _wait_quiet()
    assert results == []

    results.clear()
    gate.clear()
    assert owner.start() is True
    owner.close()
    gate.set()
    _wait_quiet()
    assert results == []
    assert owner.start() is False


def _wait_event(predicate, description: str) -> None:
    deadline = threading.Event()
    for _ in range(int(_WAIT_SECONDS * 100)):
        if predicate():
            return
        deadline.wait(0.01)
    raise AssertionError(f"timed out waiting for {description}")


def _wait_quiet() -> None:
    threading.Event().wait(0.05)
