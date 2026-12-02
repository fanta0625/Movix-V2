"""Private per-tab AI conversation runtime.

Owner: ``movix.app``. One :class:`AiConversationOwner` owns the message list,
the one active request and its lifecycle for a single Workspace tab. It is
session-only state: nothing here enters the Project, history, dirty, revision,
selection, playhead, media state, recovery candidates or Project JSON, and an
unfinished request is never restored after a restart.

The runtime is Qt-free and provider-neutral. A provider runs on one worker
thread and reports only :class:`~movix.app._ai_provider.AiStreamEvent`
values; the Qt Assistant bridge marshals those events back to the GUI thread.
Rules this module enforces:

* one request at a time per conversation, and one terminal state per request;
* cancelling withdraws acceptance immediately, so a provider result that
  arrives later never edits the message, the status or another tab;
* closing the conversation (tab closed) makes every later event a no-op;
* only a failed request can be retried, and a retry is a new request identity;
* a provider defect becomes a typed failure instead of an exception in the UI.

Every request starts with the fixed Movix assistant identity from
:mod:`movix.app._ai_assistant_identity`, so plain chat also knows what this
assistant is and can do. An authorized context never replaces that statement:
it follows it inside the same ``system`` turn.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from ._ai_asset_context import AiAssetContextSnapshot
from ._ai_assistant_identity import compose_assistant_system_prompt
from ._ai_candidate_plan import AiCandidateContext
from ._ai_chat_edit import AiChatEditContext
from ._ai_incremental_candidate import AiIncrementalContext
from ._ai_provider import (
    AiChatMessage,
    AiChatProvider,
    AiChatRequest,
    AiChatRole,
    AiFailure,
    AiFailureCode,
    AiImageContent,
    AiStreamEvent,
    AiStreamEventKind,
    AiUsage,
)
from ._ai_visual_analysis import AiVisualContext

__all__ = ()


#: The frozen request contexts one conversation may carry. Each is an opaque
#: value with a ``prompt`` and an ``epoch``; the runtime never reads the
#: Workspace, so a request's authorized context cannot widen while it runs.
#:
#: An authorized visual context additionally carries the encoded representative
#: frames and the image model of this request. Only that context can put images
#: on the wire; an ordinary message never becomes an image upload.
AiRequestContext = (
    AiAssetContextSnapshot
    | AiCandidateContext
    | AiIncrementalContext
    | AiChatEditContext
    | AiVisualContext
)


_MAX_HISTORY_MESSAGES = 40
_WORKER_NAME = "movix-ai-provider"


class AiMessageRole(str, Enum):
    """Role of one message kept by a conversation."""

    USER = "user"
    ASSISTANT = "assistant"


class AiMessageState(str, Enum):
    """Closed state of one assistant message."""

    WAITING = "waiting"
    STREAMING = "streaming"
    FINISHED = "finished"
    FAILED = "failed"
    CANCELLED = "cancelled"


_TERMINAL_MESSAGE_STATES = frozenset(
    {
        AiMessageState.FINISHED,
        AiMessageState.FAILED,
        AiMessageState.CANCELLED,
    }
)


@dataclass(frozen=True, slots=True)
class AiConversationMessage:
    """Immutable projection of one conversation entry."""

    role: AiMessageRole
    text: str
    request_id: str | None = None
    state: AiMessageState | None = None
    failure: AiFailure | None = None

    @property
    def is_assistant(self) -> bool:
        return self.role is AiMessageRole.ASSISTANT

    @property
    def is_pending(self) -> bool:
        return self.state in (
            AiMessageState.WAITING,
            AiMessageState.STREAMING,
        )


class AiConversationErrorCode(str, Enum):
    """Closed failure codes of a conversation intent."""

    EMPTY_MESSAGE = "ai_message_empty"
    BUSY = "ai_conversation_busy"
    CLOSED = "ai_conversation_closed"
    NOTHING_TO_RETRY = "ai_nothing_to_retry"
    PROVIDER_UNAVAILABLE = "ai_provider_not_configured"


class AiConversationError(Exception):
    """Typed rejection of one conversation intent."""

    def __init__(
        self,
        code: AiConversationErrorCode,
        message: str = "",
        failure: AiFailure | None = None,
    ) -> None:
        super().__init__(message or code.value)
        self.code = code
        self.message = message
        self.failure = failure


class _Entry:
    """Mutable conversation entry owned by the runtime.

    ``epoch`` is the content identity of the authorization the turn belongs to:
    the empty string for a turn authorized with no Asset context, otherwise the
    frozen snapshot's epoch. Only turns of the epoch a request is authorized
    under are sent to the provider, so withdrawing or changing the scope never
    re-sends earlier Asset metadata through provider history.
    """

    __slots__ = ("epoch", "failure", "request_id", "role", "state", "text")

    def __init__(
        self,
        role: AiMessageRole,
        text: str = "",
        *,
        request_id: str | None = None,
        state: AiMessageState | None = None,
        epoch: str = "",
    ) -> None:
        self.role = role
        self.text = text
        self.request_id = request_id
        self.state = state
        self.failure: AiFailure | None = None
        self.epoch = epoch

    def project(self) -> AiConversationMessage:
        return AiConversationMessage(
            role=self.role,
            text=self.text,
            request_id=self.request_id,
            state=self.state,
            failure=self.failure,
        )


class _Request:
    """One in-flight request identity, its frozen context and cancel flag."""

    __slots__ = (
        "asset_context",
        "assistant_entry",
        "cancel",
        "epoch",
        "request",
        "terminal",
        "text",
    )

    def __init__(
        self,
        request: AiChatRequest,
        assistant_entry: _Entry,
        text: str,
        *,
        asset_context: AiRequestContext | None,
        epoch: str,
    ) -> None:
        self.request = request
        self.assistant_entry = assistant_entry
        self.text = text
        self.asset_context = asset_context
        self.epoch = epoch
        self.cancel = threading.Event()
        self.terminal = False


def _start_worker(run: Callable[[], None]) -> None:
    thread = threading.Thread(target=run, name=_WORKER_NAME, daemon=True)
    thread.start()


def _visual_payload(
    asset_context: AiRequestContext | None,
) -> tuple[tuple[AiImageContent, ...], str]:
    """The images and image model of one request, or nothing.

    Only an authorized visual context can put pixels on the wire, and it always
    names the separate image model: the runtime never falls back to the chat
    model for a request that carries images.
    """

    if isinstance(asset_context, AiVisualContext):
        return (asset_context.images, asset_context.model)
    return ((), "")


def _with_images(
    messages: tuple[AiChatMessage, ...],
    images: tuple[AiImageContent, ...],
) -> tuple[AiChatMessage, ...]:
    """Attach the authorized frames to the request's own user turn.

    The images belong to the message the user just authorized; earlier history
    turns stay text, so a second request in the same epoch cannot silently
    re-send frames through conversation history.
    """

    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if message.role is not AiChatRole.USER:
            continue
        return messages[:index] + (
            AiChatMessage(
                AiChatRole.USER,
                message.content,
                images=images,
            ),
        ) + messages[index + 1:]
    return messages


class AiConversationOwner:
    """The one AI conversation session of a Workspace tab."""

    def __init__(
        self,
        *,
        provider_factory: Callable[[], AiChatProvider],
        emit: Callable[[AiStreamEvent], None],
        launcher: Callable[[Callable[[], None]], None] | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        self._provider_factory = provider_factory
        self._emit = emit
        self._launch = _start_worker if launcher is None else launcher
        self._timeout_seconds = timeout_seconds
        self._lock = threading.RLock()
        self._entries: list[_Entry] = []
        self._request: _Request | None = None
        self._retry_text: str | None = None
        self._retry_context: AiRequestContext | None = None
        self._retry_epoch: str = ""
        self._usage: AiUsage | None = None
        self._closed = False
        self._conversation_id = uuid.uuid4().hex

    # -- read-only projection ------------------------------------------------

    @property
    def messages(self) -> tuple[AiConversationMessage, ...]:
        with self._lock:
            return tuple(entry.project() for entry in self._entries)

    @property
    def active_request_id(self) -> str | None:
        with self._lock:
            request = self._request
            return None if request is None else request.request.request_id

    @property
    def state(self) -> AiMessageState | None:
        with self._lock:
            request = self._request
            return None if request is None else request.assistant_entry.state

    @property
    def usage(self) -> AiUsage | None:
        with self._lock:
            return self._usage

    @property
    def can_send(self) -> bool:
        with self._lock:
            return not self._closed and self._request is None

    @property
    def can_cancel(self) -> bool:
        with self._lock:
            request = self._request
            return (
                not self._closed
                and request is not None
                and not request.terminal
            )

    @property
    def can_retry(self) -> bool:
        with self._lock:
            return (
                not self._closed
                and self._request is None
                and self._retry_text is not None
            )

    @property
    def retry_context(self) -> AiRequestContext | None:
        """The frozen context a retry would resend.

        ``None`` means either "no failed request" or "the failed request had no
        Asset context"; callers pair this with :attr:`can_retry` to tell those
        two cases apart. The value is the exact snapshot captured at the failed
        request's Send, never the current Workspace state.
        """

        with self._lock:
            if self._retry_text is None:
                return None
            return self._retry_context

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    # -- intents -------------------------------------------------------------

    def send(
        self,
        text: str,
        *,
        asset_context: AiRequestContext | None = None,
    ) -> str:
        """Start one request; return its identity.

        ``asset_context`` is the frozen, already-authorized request context of
        this request (``None`` means "no Asset metadata or plan request"). This
        call is the only
        place that authorization takes effect: the runtime never reads the
        Workspace, so later selection or Project changes cannot widen or replace
        the context of a running request.

        A provider that cannot be created right now raises
        ``PROVIDER_UNAVAILABLE`` before any message exists, so the draft and
        the message list stay exactly as they were.
        """

        content = text.strip() if isinstance(text, str) else ""
        if asset_context is not None and not isinstance(
            asset_context,
            (
                AiAssetContextSnapshot,
                AiCandidateContext,
                AiIncrementalContext,
                AiChatEditContext,
                AiVisualContext,
            ),
        ):
            raise TypeError(
                "asset_context must be an AiAssetContextSnapshot, "
                "AiCandidateContext, AiIncrementalContext, AiChatEditContext, "
                "AiVisualContext or None"
            )
        with self._lock:
            if self._closed:
                raise AiConversationError(
                    AiConversationErrorCode.CLOSED,
                    "This assistant session is closed.",
                )
            if self._request is not None:
                raise AiConversationError(
                    AiConversationErrorCode.BUSY,
                    "A request is already running.",
                )
            if not content:
                raise AiConversationError(
                    AiConversationErrorCode.EMPTY_MESSAGE,
                    "An empty message cannot be sent.",
                )
        provider, failure = self._create_provider()
        if provider is None:
            raise AiConversationError(
                AiConversationErrorCode.PROVIDER_UNAVAILABLE,
                "" if failure is None else failure.message,
                failure,
            )
        with self._lock:
            if self._closed:
                raise AiConversationError(
                    AiConversationErrorCode.CLOSED,
                    "This assistant session is closed.",
                )
            return self._begin_request(
                content,
                provider,
                retry=False,
                asset_context=asset_context,
                epoch="" if asset_context is None else asset_context.epoch,
            )

    def cancel(self) -> bool:
        """Withdraw the acceptance of the active request."""

        with self._lock:
            request = self._request
            if self._closed or request is None or request.terminal:
                return False
            request.cancel.set()
            event = self._terminate(request, AiMessageState.CANCELLED)
        if event is None:
            return False
        self._emit(event)
        return True

    def retry(self) -> str:
        """Re-send the failed request as a new identity with its frozen context.

        Retry reuses the authorization snapshot captured when the failed request
        was sent. Selecting different assets or using current Project data is a
        new request, never a retry.
        """

        with self._lock:
            if self._closed:
                raise AiConversationError(
                    AiConversationErrorCode.CLOSED,
                    "This assistant session is closed.",
                )
            if self._request is not None:
                raise AiConversationError(
                    AiConversationErrorCode.BUSY,
                    "A request is already running.",
                )
            text = self._retry_text
            if text is None:
                raise AiConversationError(
                    AiConversationErrorCode.NOTHING_TO_RETRY,
                    "There is no failed request to retry.",
                )
            asset_context = self._retry_context
            epoch = self._retry_epoch
        provider, failure = self._create_provider()
        if provider is None:
            raise AiConversationError(
                AiConversationErrorCode.PROVIDER_UNAVAILABLE,
                "" if failure is None else failure.message,
                failure,
            )
        with self._lock:
            if self._closed:
                raise AiConversationError(
                    AiConversationErrorCode.CLOSED,
                    "This assistant session is closed.",
                )
            return self._begin_request(
                text,
                provider,
                retry=True,
                asset_context=asset_context,
                epoch=epoch,
            )

    def close(self) -> None:
        """End this conversation: cancel the work and ignore every late event.

        A closed conversation emits nothing, so a request that finishes after
        its tab closed can never revive a message, a status or another tab.
        """

        with self._lock:
            if self._closed:
                return
            self._closed = True
            request = self._request
            self._retry_text = None
            self._retry_context = None
            self._retry_epoch = ""
            if request is not None and not request.terminal:
                request.terminal = True
                request.cancel.set()
                request.assistant_entry.state = AiMessageState.CANCELLED

    # -- internals -----------------------------------------------------------

    def _create_provider(
        self,
    ) -> tuple[AiChatProvider | None, AiFailure | None]:
        try:
            return self._provider_factory(), None
        except AiConversationError as error:
            return None, error.failure or AiFailure(
                AiFailureCode.NOT_CONFIGURED,
                error.message,
            )
        except Exception as error:  # noqa: BLE001 - never crashes a tab
            failure = getattr(error, "failure", None)
            if not isinstance(failure, AiFailure):
                failure = AiFailure(
                    AiFailureCode.PROVIDER,
                    f"The provider could not be created: "
                    f"{error.__class__.__name__}",
                )
            return None, failure

    def _begin_request(
        self,
        text: str,
        provider: AiChatProvider,
        *,
        retry: bool,
        asset_context: AiRequestContext | None,
        epoch: str,
    ) -> str:
        request_id = f"ai-request-{uuid.uuid4().hex}"
        if retry and self._entries:
            # A retry keeps the conversation readable: the failed turn becomes
            # the pending turn again instead of adding a duplicate user line.
            assistant_entry = self._entries[-1]
            assistant_entry.text = ""
            assistant_entry.request_id = request_id
            assistant_entry.state = AiMessageState.WAITING
            assistant_entry.failure = None
            assistant_entry.epoch = epoch
        else:
            self._entries.append(_Entry(AiMessageRole.USER, text, epoch=epoch))
            assistant_entry = _Entry(
                AiMessageRole.ASSISTANT,
                "",
                request_id=request_id,
                state=AiMessageState.WAITING,
                epoch=epoch,
            )
            self._entries.append(assistant_entry)
        messages = self._history(epoch)
        images, model = _visual_payload(asset_context)
        if images:
            messages = _with_images(messages, images)
        # Every request starts with the fixed Movix assistant identity, so plain
        # chat also knows what this assistant is and can do. An authorized
        # context keeps its structured data in that same system turn, after the
        # identity rules: it is data for the model, not part of the user's
        # message, and neither form can widen the authorization of a request.
        messages = (
            AiChatMessage(
                AiChatRole.SYSTEM,
                compose_assistant_system_prompt(
                    None if asset_context is None else asset_context.prompt
                ),
            ),
        ) + messages
        request = AiChatRequest(
            request_id=request_id,
            messages=messages,
            timeout_seconds=self._timeout_seconds,
            conversation_id=self._conversation_id,
            model=model,
        )
        record = _Request(
            request,
            assistant_entry,
            text,
            asset_context=asset_context,
            epoch=epoch,
        )
        self._request = record
        self._retry_text = None
        self._retry_context = None
        self._retry_epoch = ""
        self._usage = None
        self._launch(lambda: self._run(record, provider))
        return request_id

    def _history(self, epoch: str) -> tuple[AiChatMessage, ...]:
        """The real turns of one authorization epoch only.

        Turns authorized under another scope (or with no Asset context while
        this request attaches assets) are omitted entirely: provider history is
        not a second, silent authorization. Failed and cancelled turns keep
        their existing filtering.
        """

        turns: list[AiChatMessage] = []
        for entry in self._entries:
            if entry.epoch != epoch:
                continue
            if entry.role is AiMessageRole.USER:
                turns.append(AiChatMessage(AiChatRole.USER, entry.text))
            elif (
                entry.state is AiMessageState.FINISHED and entry.text.strip()
            ):
                turns.append(AiChatMessage(AiChatRole.ASSISTANT, entry.text))
        return tuple(turns[-_MAX_HISTORY_MESSAGES:])

    def _run(self, record: _Request, provider: AiChatProvider) -> None:
        try:
            provider.stream(
                record.request,
                emit=lambda event: self._handle_event(record, event),
                is_cancelled=record.cancel.is_set,
            )
        except Exception as error:  # noqa: BLE001 - adapter defects are typed
            self._fail(
                record,
                AiFailure(
                    AiFailureCode.PROVIDER,
                    f"The provider stream failed: {error.__class__.__name__}",
                ),
            )
            return
        self._finish_without_terminal(record)

    def _finish_without_terminal(self, record: _Request) -> None:
        """A provider that returns without a terminal event is a failure.

        Returning silently is not completion evidence: the text that already
        arrived stays in the message, and the request becomes retryable instead
        of being reported as finished.
        """

        with self._lock:
            event = self._terminate(
                record,
                AiMessageState.FAILED,
                failure=AiFailure(
                    AiFailureCode.INVALID_RESPONSE,
                    "The provider ended the request without a terminal event.",
                ),
            )
        if event is not None:
            self._emit(event)
    def _handle_event(self, record: _Request, event: AiStreamEvent) -> None:
        """Apply one provider event, dropping every superseded event."""

        outgoing: AiStreamEvent | None = None
        with self._lock:
            if self._closed:
                return
            if self._request is not record or record.terminal:
                # A cancelled, finished or replaced request owns nothing.
                return
            if event.request_id != record.request.request_id:
                return
            if event.kind is AiStreamEventKind.REQUEST_STARTED:
                record.assistant_entry.state = AiMessageState.STREAMING
                outgoing = event
            elif event.kind is AiStreamEventKind.STATUS_CHANGED:
                outgoing = event
            elif event.kind is AiStreamEventKind.TEXT_DELTA:
                record.assistant_entry.text += event.text
                outgoing = event
            elif event.kind is AiStreamEventKind.USAGE_UPDATED:
                self._usage = event.usage
                outgoing = event
            elif event.kind is AiStreamEventKind.REQUEST_FAILED:
                failure = event.failure or AiFailure(
                    AiFailureCode.PROVIDER,
                    "The provider reported a failure.",
                )
                outgoing = self._terminate(
                    record,
                    AiMessageState.FAILED,
                    failure=failure,
                )
            elif event.kind is AiStreamEventKind.REQUEST_CANCELLED:
                outgoing = self._terminate(
                    record,
                    AiMessageState.CANCELLED,
                )
            elif event.kind is AiStreamEventKind.REQUEST_FINISHED:
                if event.usage is not None:
                    self._usage = event.usage
                outgoing = self._terminate(
                    record,
                    AiMessageState.FINISHED,
                )
        if outgoing is not None:
            self._emit(outgoing)

    def _fail(self, record: _Request, failure: AiFailure) -> None:
        with self._lock:
            event = self._terminate(
                record,
                AiMessageState.FAILED,
                failure=failure,
            )
        if event is not None:
            self._emit(event)

    def _terminate(
        self,
        record: _Request,
        state: AiMessageState,
        *,
        failure: AiFailure | None = None,
    ) -> AiStreamEvent | None:
        """Move one request to its single terminal state.

        Returns the event to publish, or ``None`` when this request already
        reached a terminal state (the second terminal attempt is dropped).
        """

        if record.terminal:
            return None
        record.terminal = True
        record.assistant_entry.state = state
        record.assistant_entry.failure = failure
        if self._request is record:
            self._request = None
        if state is AiMessageState.FAILED:
            self._retry_text = record.text
            self._retry_context = record.asset_context
            self._retry_epoch = record.epoch
            kind = AiStreamEventKind.REQUEST_FAILED
        elif state is AiMessageState.CANCELLED:
            self._retry_text = None
            self._retry_context = None
            self._retry_epoch = ""
            kind = AiStreamEventKind.REQUEST_CANCELLED
        else:
            self._retry_text = None
            self._retry_context = None
            self._retry_epoch = ""
            kind = AiStreamEventKind.REQUEST_FINISHED
        return AiStreamEvent(
            kind,
            record.request.request_id,
            status=state.value,
            usage=self._usage if state is AiMessageState.FINISHED else None,
            failure=failure,
        )


class AiConnectionTestOwner:
    """One bounded provider-connection probe for the Assistant settings.

    The probe runs off the GUI thread and only the newest probe may report;
    a cancelled or superseded probe result is dropped instead of flipping the
    visible status of a newer configuration.
    """

    def __init__(
        self,
        *,
        tester: Callable[[], AiFailure | None],
        emit: Callable[[AiFailure | None], None],
        launcher: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        self._tester = tester
        self._emit = emit
        self._launch = _start_worker if launcher is None else launcher
        self._lock = threading.RLock()
        self._generation = 0
        self._running = False
        self._closed = False

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    def start(self) -> bool:
        with self._lock:
            if self._closed or self._running:
                return False
            self._running = True
            self._generation += 1
            generation = self._generation
        self._launch(lambda: self._run(generation))
        return True

    def cancel(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
            self._generation += 1

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._running = False
            self._generation += 1

    def _run(self, generation: int) -> None:
        try:
            failure = self._tester()
        except Exception as error:  # noqa: BLE001 - a probe never crashes a tab
            failure = AiFailure(
                AiFailureCode.PROVIDER,
                f"The provider test failed: {error.__class__.__name__}",
            )
        with self._lock:
            if self._closed or generation != self._generation:
                return
            self._running = False
            self._generation += 1
        self._emit(failure)
