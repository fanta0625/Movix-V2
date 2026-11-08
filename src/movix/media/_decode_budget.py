"""Interaction-priority coordination for every background media decode.

Two different policies live here and they are **not** substitutes:

* a per-decoder thread ceiling (:func:`background_decode_threads`), which only
  bounds how many codec threads one background decoder may open. Two of those
  decoders still add up, so this value is not a global concurrency budget;
* the process-wide interaction priority in this module, which is the actual
  global admission rule: while any interactive media decode is in flight
  (:class:`InteractiveDecodeLease`), every background decoder must wait for its
  turn before starting the next decode step.  The wait is bounded so a long
  interaction can never starve the physical verification scan.

Preview owns the interactive side: it is the path the user is watching and its
latency is visible frame by frame. Background owners (the full verification
scan, Timeline prefetch, representative thumbnails) must never add decode work
to the machine while an interactive frame demand is being served.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import os
from threading import Event
import threading
import time
from typing import Protocol

MAX_BACKGROUND_DECODE_THREADS = 4
"""Hard ceiling for one background decoder, whatever the host size."""

MAX_INTERACTIVE_LEASE_SECONDS = 5.0
"""Longest one interactive lease may gate background decode without refresh.

A lease is opened per authoritative interactive demand and closed by the same
owner when that demand ends.  If a delivery is lost downstream the lease would
otherwise gate *every* background decode step forever: each step only waits
``DEFAULT_BACKGROUND_TURN_WAIT_SECONDS``, but it waits on every step, so the
same file's verification scan cannot make real progress.  One production frame
demand is refreshed far faster than this bound (tens of milliseconds), so a live
interaction is unaffected while a stale lease cannot starve verification.
"""

DEFAULT_BACKGROUND_TURN_WAIT_SECONDS = 0.25
"""Longest one background decode step defers to an interactive demand.

The wait is per decode step, so a long interaction only slows background work
down instead of stopping it: the scan or the prefetch resumes as soon as the
interactive demand is served or this bound expires.

An explicit :class:`BackgroundDecodePause` is different: it is not bounded,
because the user is actively driving Preview (scrubbing, dragging the playhead
or playing back) and a physical verification scan must not advance at all for
the duration. It is always interruptible by the caller's cancel event, so a
worker that is being cancelled never blocks on the gate.
"""

BACKGROUND_GATE_POLL_SECONDS = 0.02
"""Longest one waiting background step blocks before re-checking its gate.

The poll only re-reads the shared condition and the caller's cancel event; it
is not a decode step, so a paused scan stays parked from one frame to the next.
"""


def _cores_per_background_decoder() -> int:
    """One background decoder per this many cores.

    Measured on a 12-core Windows host with the 4K H.264 import fixture: a
    6-thread full scan moved the concurrent Timeline first image from 318 ms to
    1496 ms, while 4 threads kept it at 259 ms for ~28% more scan wall time.
    """

    return 3


class _ThreadableStream(Protocol):
    thread_type: str
    codec_context: object


def background_decode_threads() -> int:
    """Codec threads one background decoder may use on this host."""

    cores = os.cpu_count() or 1
    if cores <= 2:
        return 1
    return max(
        1,
        min(
            MAX_BACKGROUND_DECODE_THREADS,
            cores // _cores_per_background_decoder(),
        ),
    )


def apply_background_decode_budget(stream: _ThreadableStream) -> int:
    """Bound one PyAV video stream before its decoder is opened.

    Slice+frame threading is requested so both kinds of stream benefit; the
    count leaves at least half of the host to Preview and the UI thread.
    Returns the applied thread count so a caller can report it.
    """

    count = background_decode_threads()
    try:
        stream.thread_type = "AUTO"
        stream.codec_context.thread_count = count
    except (AttributeError, ValueError, TypeError):
        # A stream type without those attributes simply keeps its own default.
        return 0
    return count


class _DecodePriorityCoordinator:
    """Process-wide owner of the interactive/background admission rule."""

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._leases: dict[int, float] = {}
        self._pauses: dict[int, str] = {}
        self._next_lease_id = 0
        self._next_pause_id = 0
        self._acquired = 0
        self._expired = 0
        self._pause_acquired = 0
        self._pause_waits = 0
        self._deferrals = 0
        self._deferred_seconds = 0.0

    def acquire(self) -> int:
        with self._condition:
            self._next_lease_id += 1
            lease_id = self._next_lease_id
            self._leases[lease_id] = time.monotonic()
            self._acquired += 1
            return lease_id

    def release(self, lease_id: int) -> None:
        with self._condition:
            self._leases.pop(lease_id, None)
            if not self._leases:
                self._condition.notify_all()

    def begin_pause(self, reason: str) -> int:
        """Open one nested background-decode pause and return its identity.

        Pauses are reference counted: two tabs interacting at the same time
        hold two live pauses, and background work may only resume once both
        were released.
        """

        if not isinstance(reason, str) or not reason:
            raise ValueError("reason must be a non-empty string")
        with self._condition:
            self._next_pause_id += 1
            pause_id = self._next_pause_id
            self._pauses[pause_id] = reason
            self._pause_acquired += 1
            return pause_id

    def end_pause(self, pause_id: int) -> None:
        with self._condition:
            if self._pauses.pop(pause_id, None) is None:
                return
            if not self._pauses:
                self._condition.notify_all()

    @property
    def paused(self) -> bool:
        """Whether at least one owner currently pauses background decode."""

        with self._condition:
            return bool(self._pauses)

    @property
    def pause_depth(self) -> int:
        with self._condition:
            return len(self._pauses)

    def _live_leases_locked(self, now: float) -> dict[int, float]:
        """Drop leases nobody released in time and return the live ones."""

        stale = [
            lease_id
            for lease_id, started in self._leases.items()
            if now - started > MAX_INTERACTIVE_LEASE_SECONDS
        ]
        for lease_id in stale:
            del self._leases[lease_id]
        if stale:
            self._expired += len(stale)
            if not self._leases:
                self._condition.notify_all()
        return self._leases

    def is_live(self, lease_id: int) -> bool:
        """Whether one lease still gates background decode."""

        with self._condition:
            return lease_id in self._live_leases_locked(time.monotonic())

    @property
    def interactive_leases(self) -> int:
        with self._condition:
            return len(self._live_leases_locked(time.monotonic()))

    def wait_for_turn(
        self,
        max_wait_seconds: float = DEFAULT_BACKGROUND_TURN_WAIT_SECONDS,
        *,
        cancel_event: Event | None = None,
        respect_pause: bool = True,
    ) -> bool:
        """Block until this background step may decode.

        A live :class:`BackgroundDecodePause` parks the step until every pause
        is released (unbounded, because the user is interacting); an
        interactive lease additionally defers it for at most
        ``max_wait_seconds`` so verification still makes progress during long
        playback. ``cancel_event`` ends the wait immediately, so a cancelled
        worker never blocks on the gate.

        Returns ``True`` when this call actually deferred, ``False`` when it
        could run straight away (or was cancelled).
        """

        if max_wait_seconds < 0:
            raise ValueError("max_wait_seconds must be non-negative")

        def cancelled() -> bool:
            return cancel_event is not None and cancel_event.is_set()

        if cancelled():
            return False
        deferred = False
        with self._condition:
            if respect_pause and self._pauses:
                self._pause_waits += 1
                deferred = True
                while self._pauses:
                    if cancelled():
                        return True
                    self._condition.wait(BACKGROUND_GATE_POLL_SECONDS)
            if not self._live_leases_locked(time.monotonic()):
                return deferred
            deadline = time.monotonic() + max_wait_seconds
            started = time.monotonic()
            self._deferrals += 1
            while self._live_leases_locked(time.monotonic()):
                if cancelled():
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(
                    min(remaining, BACKGROUND_GATE_POLL_SECONDS)
                )
            self._deferred_seconds += max(0.0, time.monotonic() - started)
            return True

    def snapshot(self) -> dict[str, float]:
        """Diagnostic counters; never product state."""

        with self._condition:
            live = len(self._live_leases_locked(time.monotonic()))
            return {
                "interactive_leases": float(live),
                "leases_acquired": float(self._acquired),
                "expired_leases": float(self._expired),
                "background_pauses": float(len(self._pauses)),
                "pauses_acquired": float(self._pause_acquired),
                "pause_deferrals": float(self._pause_waits),
                "background_deferrals": float(self._deferrals),
                "background_deferred_seconds": round(self._deferred_seconds, 6),
            }


_COORDINATOR = _DecodePriorityCoordinator()


class InteractiveDecodeLease:
    """One in-flight interactive media decode.

    Every background decoder defers to the next decode step while at least one
    lease is open.  The lease is runtime state only: it never enters the
    Project, history, dirty, revision, Media observation or any saved document.
    """

    __slots__ = ("_reason", "_released", "_lease_id")

    def __init__(self, reason: str) -> None:
        if not isinstance(reason, str) or not reason:
            raise ValueError("reason must be a non-empty string")
        self._reason = reason
        self._released = False
        self._lease_id = _COORDINATOR.acquire()

    @property
    def reason(self) -> str:
        return self._reason

    @property
    def released(self) -> bool:
        return self._released

    @property
    def expired(self) -> bool:
        """True once this lease stopped gating background work on its own.

        Expiry only ends the *priority* the lease granted: the owner still has
        to finish (or abandon) its work and call :meth:`release`.  Nothing else
        is released here, and the demand itself is never cancelled by it.
        """

        if self._released:
            return False
        return not _COORDINATOR.is_live(self._lease_id)

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        _COORDINATOR.release(self._lease_id)

    def __enter__(self) -> InteractiveDecodeLease:
        return self

    def __exit__(self, *_: object) -> None:
        self.release()


class BackgroundDecodePause:
    """One nested, releasable pause of every background media decode.

    Preview holds a pause while the user is scrubbing, dragging the playhead or
    playing back: during that window the physical ``FULL_SCAN`` verification,
    Timeline prefetch and representative thumbnails must not advance their next
    physical decode step. The pause never closes, cancels or rewinds a decoder,
    never cancels an observation task and never enters the Project, history,
    dirty, revision or any saved document; releasing it simply lets the parked
    work continue from the decoder position it already reached.

    Pauses are process-wide and reference counted, so several tabs that are
    interacting at the same time keep background work parked until the last of
    them releases. An owner must release its own pause exactly once (repeated
    releases are ignored) and must never release another owner's pause.
    """

    __slots__ = ("_reason", "_pause_id", "_released")

    def __init__(self, reason: str) -> None:
        if not isinstance(reason, str) or not reason:
            raise ValueError("reason must be a non-empty string")
        self._reason = reason
        self._released = False
        self._pause_id = _COORDINATOR.begin_pause(reason)

    @property
    def reason(self) -> str:
        return self._reason

    @property
    def released(self) -> bool:
        return self._released

    def nested(self, reason: str) -> BackgroundDecodePause:
        """Open a second, independent pause (for example one more tab)."""

        return BackgroundDecodePause(reason or self._reason)

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        _COORDINATOR.end_pause(self._pause_id)

    def __enter__(self) -> BackgroundDecodePause:
        return self

    def __exit__(self, *_: object) -> None:
        self.release()


def background_decode_pause(reason: str) -> BackgroundDecodePause:
    """Open one background-decode pause owned by the calling runtime."""

    return BackgroundDecodePause(reason)


def background_decode_is_paused() -> bool:
    """Whether any owner currently pauses background media decode."""

    return _COORDINATOR.paused


def background_decode_pause_depth() -> int:
    """How many nested background-decode pauses are live right now."""

    return _COORDINATOR.pause_depth


def wait_for_background_decode_turn(
    max_wait_seconds: float = DEFAULT_BACKGROUND_TURN_WAIT_SECONDS,
    *,
    cancel_event: Event | None = None,
    respect_pause: bool = True,
) -> bool:
    """Bound one background decode step to the interactive demand.

    Call this immediately before a background decode step. It returns ``True``
    when the step deferred to interactive work and ``False`` when it ran
    straight away (or the caller's ``cancel_event`` was already set), so a
    caller can report the interference it accepted. ``respect_pause=False`` is
    reserved for work the user is looking at right now (visible Timeline cells
    and Program Preview itself), which must keep working while background
    verification is paused.
    """

    return _COORDINATOR.wait_for_turn(
        max_wait_seconds,
        cancel_event=cancel_event,
        respect_pause=respect_pause,
    )


def interactive_decode_priority(reason: str) -> InteractiveDecodeLease:
    """Open one interactive decode lease for the ``with`` block."""

    return InteractiveDecodeLease(reason)


@contextmanager
def background_decode_step(
    *,
    cancel_event: Event | None = None,
    respect_pause: bool = True,
) -> Iterator[bool]:
    """Yield whether this background step had to defer to interactive work."""

    yield wait_for_background_decode_turn(
        cancel_event=cancel_event,
        respect_pause=respect_pause,
    )


def decode_priority_snapshot() -> dict[str, float]:
    """Diagnostic snapshot of the shared interaction priority."""

    return _COORDINATOR.snapshot()


__all__ = [
    "BACKGROUND_GATE_POLL_SECONDS",
    "BackgroundDecodePause",
    "DEFAULT_BACKGROUND_TURN_WAIT_SECONDS",
    "InteractiveDecodeLease",
    "background_decode_is_paused",
    "background_decode_pause",
    "background_decode_pause_depth",
    "MAX_BACKGROUND_DECODE_THREADS",
    "MAX_INTERACTIVE_LEASE_SECONDS",
    "apply_background_decode_budget",
    "background_decode_step",
    "background_decode_threads",
    "decode_priority_snapshot",
    "interactive_decode_priority",
    "wait_for_background_decode_turn",
]
