"""Deterministic fake AI providers for tests and development only.

Owner: ``movix.app``. Nothing here is a product path: the fake providers are
never selected by the Assistant settings surface, never installed as a default
or fallback, and never shipped as an answer to a real user request. They exist
so the conversation runtime, the API-key adapter and the Qt bridge can be
driven without a network, with exact control over ordering, cancellation and
late events.

Two fakes cover the two boundaries:

* :class:`FakeChatProvider` implements the provider contract directly, so the
  runtime can be driven with scripted deltas, delays, failures, ignored
  cancellation and post-cancel events;
* :class:`FakeHttpTransport` answers the API-key adapter at its single HTTP
  seam, so the OpenAI-compatible wire parsing is tested with real bytes and a
  real connection-test payload.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Iterator

from ._ai_provider import (
    AiChatRequest,
    AiFailure,
    AiFailureCode,
    AiHttpRequest,
    AiHttpResponse,
    AiProviderFailure,
    AiStreamEvent,
    AiStreamEventKind,
    AiUsage,
)

__all__ = ()


@dataclass(slots=True)
class FakeChatScript:
    """Exact behaviour of one scripted provider run."""

    deltas: tuple[str, ...] = ("Hello", " world")
    start_delay_seconds: float = 0.0
    delta_delay_seconds: float = 0.0
    failure: AiFailure | None = None
    probe_failure: AiFailure | None = None
    usage: AiUsage | None = None
    honour_cancel: bool = True
    late_deltas_after_cancel: int = 0
    emit_terminal: bool = True
    emit_started: bool = True
    started: threading.Event = field(default_factory=threading.Event)
    finished: threading.Event = field(default_factory=threading.Event)


class FakeChatProvider:
    """Scripted provider that reports only provider-neutral events."""

    def __init__(self, script: FakeChatScript | None = None) -> None:
        self.script = FakeChatScript() if script is None else script
        self.requests: list[AiChatRequest] = []
        self.probe_calls = 0

    def stream(
        self,
        request: AiChatRequest,
        *,
        emit: Callable[[AiStreamEvent], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        script = self.script
        self.requests.append(request)
        try:
            if script.start_delay_seconds:
                time.sleep(script.start_delay_seconds)
            if script.emit_started:
                emit(
                    AiStreamEvent(
                        AiStreamEventKind.REQUEST_STARTED,
                        request.request_id,
                        status="connecting",
                    )
                )
            script.started.set()
            if script.honour_cancel and is_cancelled():
                return
            for delta in script.deltas:
                if script.delta_delay_seconds:
                    time.sleep(script.delta_delay_seconds)
                if script.honour_cancel and is_cancelled():
                    return
                emit(
                    AiStreamEvent(
                        AiStreamEventKind.TEXT_DELTA,
                        request.request_id,
                        text=delta,
                    )
                )
            if script.honour_cancel and is_cancelled():
                return
            if script.late_deltas_after_cancel and is_cancelled():
                # Prove that a provider speaking after cancellation cannot
                # change the message the user already sees.
                for _ in range(script.late_deltas_after_cancel):
                    emit(
                        AiStreamEvent(
                            AiStreamEventKind.TEXT_DELTA,
                            request.request_id,
                            text="late",
                        )
                    )
                return
            if script.failure is not None:
                emit(
                    AiStreamEvent(
                        AiStreamEventKind.REQUEST_FAILED,
                        request.request_id,
                        failure=script.failure,
                    )
                )
                return
            if script.usage is not None:
                emit(
                    AiStreamEvent(
                        AiStreamEventKind.USAGE_UPDATED,
                        request.request_id,
                        usage=script.usage,
                    )
                )
            if script.emit_terminal:
                emit(
                    AiStreamEvent(
                        AiStreamEventKind.REQUEST_FINISHED,
                        request.request_id,
                        status="finished",
                        usage=script.usage,
                    )
                )
        finally:
            script.finished.set()

    def probe(self, *, timeout_seconds: float) -> None:
        self.probe_calls += 1
        failure = self.script.probe_failure
        if failure is not None:
            raise AiProviderFailure(failure)


class FakeHttpResponse:
    """One scripted HTTP answer for the API-key adapter."""

    def __init__(
        self,
        *,
        status_code: int = 200,
        lines: tuple[bytes, ...] = (),
        reason: str = "",
    ) -> None:
        self._status_code = status_code
        self._lines = lines
        self._reason = reason
        self.closed = False

    @property
    def status_code(self) -> int:
        return self._status_code

    @property
    def reason(self) -> str:
        return self._reason

    def iter_lines(self) -> Iterator[bytes]:
        return iter(self._lines)

    def close(self) -> None:
        self.closed = True


class FakeHttpTransport:
    """Record every outbound request and answer with the scripted response."""

    def __init__(
        self,
        responses: tuple[FakeHttpResponse | BaseException, ...] = (),
    ) -> None:
        self._responses = list(responses)
        self.requests: list[AiHttpRequest] = []

    def open(self, request: AiHttpRequest) -> AiHttpResponse:
        self.requests.append(request)
        if not self._responses:
            raise AssertionError("no scripted HTTP response is left")
        response = self._responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


def sse_delta(text: str) -> bytes:
    """One OpenAI-compatible streaming text delta line."""

    payload = {
        "choices": [{"delta": {"content": text}, "index": 0}],
    }
    return b"data: " + json.dumps(payload).encode("utf-8") + b"\n"


def sse_usage(prompt_tokens: int, completion_tokens: int) -> bytes:
    payload = {
        "choices": [],
        "usage": {
            "completion_tokens": completion_tokens,
            "prompt_tokens": prompt_tokens,
        },
    }
    return b"data: " + json.dumps(payload).encode("utf-8") + b"\n"


def sse_done() -> bytes:
    return b"data: [DONE]\n"


def sse_raw(text: str) -> bytes:
    """One arbitrary ``data:`` line, used to script an invalid payload."""

    return b"data: " + text.encode("utf-8") + b"\n"


def chat_completion_payload() -> bytes:
    """A minimal successful non-streaming chat completion body."""

    payload = {
        "choices": [
            {
                "index": 0,
                "message": {"content": "ok", "role": "assistant"},
            }
        ],
        "object": "chat.completion",
    }
    return json.dumps(payload).encode("utf-8")


def provider_failure(
    code: AiFailureCode = AiFailureCode.PROVIDER,
    message: str = "The fake provider failed.",
) -> AiFailure:
    return AiFailure(code, message)
