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
        self._next_lease_id = 0
        self._acquired = 0
        self._expired = 0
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
    ) -> bool:
        """Block until no interactive lease is active, at most ``max_wait_seconds``.

        Returns ``True`` when this call actually deferred to an interactive
        demand, ``False`` when no interactive decode was in flight.
        """

        if max_wait_seconds < 0:
            raise ValueError("max_wait_seconds must be non-negative")
        deadline = time.monotonic() + max_wait_seconds
        with self._condition:
            if not self._live_leases_locked(time.monotonic()):
                return False
            started = time.monotonic()
            self._deferrals += 1
            while self._live_leases_locked(time.monotonic()):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(min(remaining, 0.05))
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


def wait_for_background_decode_turn(
    max_wait_seconds: float = DEFAULT_BACKGROUND_TURN_WAIT_SECONDS,
) -> bool:
    """Bound one background decode step to the interactive demand.

    Call this immediately before a background decode step. It returns ``True``
    when the step deferred to an interactive decode and ``False`` when it ran
    straight away, so a caller can report the interference it accepted.
    """

    return _COORDINATOR.wait_for_turn(max_wait_seconds)


def interactive_decode_priority(reason: str) -> InteractiveDecodeLease:
    """Open one interactive decode lease for the ``with`` block."""

    return InteractiveDecodeLease(reason)


@contextmanager
def background_decode_step() -> Iterator[bool]:
    """Yield whether this background step had to defer to interactive work."""

    yield wait_for_background_decode_turn()


def decode_priority_snapshot() -> dict[str, float]:
    """Diagnostic snapshot of the shared interaction priority."""

    return _COORDINATOR.snapshot()


__all__ = [
    "DEFAULT_BACKGROUND_TURN_WAIT_SECONDS",
    "InteractiveDecodeLease",
    "MAX_BACKGROUND_DECODE_THREADS",
    "MAX_INTERACTIVE_LEASE_SECONDS",
    "apply_background_decode_budget",
    "background_decode_step",
    "background_decode_threads",
    "decode_priority_snapshot",
    "interactive_decode_priority",
    "wait_for_background_decode_turn",
]
