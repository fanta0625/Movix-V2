"""Background proxy generation for heavy or hard-to-decode sources.

Owner: ``movix.app``. This scheduler owns *when* a source gets a runtime proxy,
runs the encoding off the UI thread, and projects one typed status per Asset. It
is deliberately thin:

* the proxy artefact, its metadata, its verified facts and its quota belong to
  :class:`~movix.media.proxy.ProxyMediaOwner`;
* the *decision* to ask for a proxy belongs to
  :class:`~movix.app.proxy_policy.ProxyPolicyOwner` (import prediction, real
  playback feedback and the session ``auto``/``force``/``off`` choice);
* the encode raster and the trigger thresholds belong to ``movix.media``
  (:func:`movix.media.proxy.plan_proxy_spec`,
  :func:`movix.media.proxy_policy.evaluate_proxy_trigger`);
* original/proxy decode decisions belong to
  :class:`~movix.app.runtime_decode_source.RuntimeDecodeSourceResolver`;
* this module only owns the work queue, its interests, cancellation and the
  typed per-Asset status a Media Panel row displays.

Nothing here enters the Project, history, dirty, revision, recovery or Export:
a proxy is deletable derived media and a failure simply leaves the original in
use.

Generation is single-flight **per binding** (one original revision + one encode
spec), not per consumer: several tabs asking for the same source share one
encode, and a consumer that turns its policy off withdraws only its own
interest. Only when no interest remains is the job cancelled, so one tab can
never cancel another tab's shared work.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from threading import Event, RLock, Thread

from movix.media.proxy import (
    PROXY_GENERATION_CANCELLED,
    ProxyBinding,
    ProxyGenerationError,
    ProxyGenerationPlan,
    ProxyMediaOwner,
    ProxyRecord,
    ProxySpec,
    ProxyState,
    generate_proxy_media,
)

DEFAULT_MAX_ACTIVE_PROXY_GENERATIONS = 1

ProxyEncoder = Callable[[ProxyGenerationPlan, Event], None]
"""Blocking encoder callable; raises on failure, honours the cancel event."""

ProxyStatusListener = Callable[["ProxyWorkStatus"], None]
"""Receives every status transition; must not block or write Project state."""


class ProxyWorkState(str, Enum):
    """Closed runtime status of one Asset's proxy generation."""

    NOT_PROXIED = "not_proxied"
    QUEUED = "queued"
    GENERATING = "generating"
    READY = "ready"
    FAILED = "failed"
    STALE = "stale"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class ProxyWorkStatus:
    """Typed status of one Asset's proxy, as projected to the UI."""

    asset_id: str
    state: ProxyWorkState
    failure: str | None = None
    byte_size: int = 0
    proxy_revision: str | None = None
    trigger: str | None = None
    """Stable token of the policy reason that asked for the proxy.

    It is a diagnostic, never a claim about decoding: a ``ready`` proxy with a
    trigger does not mean Preview is currently decoding it.
    """

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(self.state, ProxyWorkState):
            raise TypeError("state must be a ProxyWorkState")
        if self.state is ProxyWorkState.FAILED and not self.failure:
            raise ValueError("a failed proxy status carries a failure code")
        if self.trigger is not None and (
            not isinstance(self.trigger, str) or not self.trigger
        ):
            raise ValueError("trigger must be a non-empty string or None")

    @property
    def is_terminal(self) -> bool:
        return self.state in (
            ProxyWorkState.READY,
            ProxyWorkState.FAILED,
            ProxyWorkState.CANCELLED,
            ProxyWorkState.NOT_PROXIED,
        )


@dataclass(frozen=True, slots=True)
class ProxyGenerationRequest:
    """One runtime request to generate a proxy for one original revision."""

    scope: str
    asset_id: str
    original_path: Path
    media_revision: str
    spec: ProxySpec
    trigger: str | None = None

    def __post_init__(self) -> None:
        for name in ("scope", "asset_id", "media_revision"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty string")
        object.__setattr__(self, "original_path", Path(self.original_path))
        if not isinstance(self.spec, ProxySpec):
            raise TypeError("spec must be a ProxySpec")
        if self.trigger is not None and (
            not isinstance(self.trigger, str) or not self.trigger
        ):
            raise ValueError("trigger must be a non-empty string or None")

    @property
    def binding(self) -> ProxyBinding:
        return ProxyBinding(self.original_path, self.media_revision, self.spec)


@dataclass(frozen=True, slots=True)
class _Interest:
    """One consumer (tab scope + Asset) that currently wants this job."""

    scope: str
    asset_id: str
    trigger: str | None = None


@dataclass(slots=True)
class _Job:
    binding: ProxyBinding
    cancel: Event
    interests: dict[tuple[str, str], _Interest] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return self.binding.key


class ProxyGenerationScheduler:
    """Bounded, cancellable background generation of runtime proxies."""

    def __init__(
        self,
        proxy_owner: ProxyMediaOwner,
        *,
        max_active: int = DEFAULT_MAX_ACTIVE_PROXY_GENERATIONS,
        encoder: ProxyEncoder | None = None,
        spawn: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        if not isinstance(proxy_owner, ProxyMediaOwner):
            raise TypeError("proxy_owner must be a ProxyMediaOwner")
        if (
            isinstance(max_active, bool)
            or not isinstance(max_active, int)
            or max_active < 1
        ):
            raise ValueError("max_active must be a positive integer")
        self._lock = RLock()
        self._proxy_owner = proxy_owner
        self._max_active = max_active
        self._encoder = encoder or _default_encoder
        self._spawn = spawn or _spawn_thread
        self._queue: deque[_Job] = deque()
        self._active: dict[str, _Job] = {}
        self._by_binding: dict[str, _Job] = {}
        self._status: dict[str, ProxyWorkStatus] = {}
        self._listeners: list[ProxyStatusListener] = []
        self._closed = False
        self._completed = 0
        self._failed = 0
        self._started = 0
        self._shared_requests = 0
        self._released = 0

    @property
    def proxy_owner(self) -> ProxyMediaOwner:
        return self._proxy_owner

    def status(self, asset_id: str) -> ProxyWorkStatus:
        with self._lock:
            known = self._status.get(asset_id)
        if known is not None:
            return known
        return ProxyWorkStatus(asset_id, ProxyWorkState.NOT_PROXIED)

    def add_status_listener(self, listener: ProxyStatusListener) -> None:
        """Register one non-blocking status observer (UI projection)."""

        if not callable(listener):
            raise TypeError("listener must be callable")
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def remove_status_listener(self, listener: ProxyStatusListener) -> None:
        """Stop notifying one observer; unknown listeners are ignored."""

        with self._lock:
            try:
                self._listeners.remove(listener)
            except ValueError:
                return

    def request(self, request: ProxyGenerationRequest) -> ProxyWorkStatus:
        """Ask for a proxy; a no-op when one is ready or already in flight."""

        if not isinstance(request, ProxyGenerationRequest):
            raise TypeError("request must be a ProxyGenerationRequest")
        binding = request.binding
        interest = _Interest(request.scope, request.asset_id, request.trigger)
        with self._lock:
            if self._closed:
                return self.status(request.asset_id)
            existing = self._by_binding.get(binding.key)
            if existing is not None:
                # A shared job: this consumer joins instead of starting a second
                # encode for the same original revision and spec.
                self._shared_requests += 1
                existing.interests[(interest.scope, interest.asset_id)] = interest
                state = (
                    ProxyWorkState.GENERATING
                    if self._active.get(binding.key) is existing
                    else ProxyWorkState.QUEUED
                )
                return self._set_status(
                    ProxyWorkStatus(
                        request.asset_id,
                        state,
                        trigger=request.trigger,
                    )
                )
            record = self._proxy_owner.record(binding)
            if record.state is ProxyState.READY:
                return self._set_status(self._ready_status(request, record))
            job = _Job(binding, Event(), {(interest.scope, interest.asset_id): interest})
            self._queue.append(job)
            self._by_binding[binding.key] = job
            self._proxy_owner.mark_generating(binding)
            status = ProxyWorkStatus(
                request.asset_id,
                ProxyWorkState.QUEUED,
                trigger=request.trigger,
            )
        self._set_status(status)
        self._pump()
        return status

    def release(self, scope: str, asset_id: str) -> None:
        """Withdraw one consumer's interest in one Asset's proxy.

        This is the ``off`` policy action: the artefact is never deleted, other
        consumers of the same binding keep their job, and only a job nobody
        wants any more is cancelled.
        """

        if not isinstance(scope, str) or not scope:
            raise ValueError("scope must be a non-empty string")
        if not isinstance(asset_id, str) or not asset_id:
            raise ValueError("asset_id must be a non-empty string")
        cancelled_here = False
        with self._lock:
            for job in tuple(self._by_binding.values()):
                interest = job.interests.pop((scope, asset_id), None)
                if interest is None:
                    continue
                self._released += 1
                if job.interests:
                    # Another consumer still wants this exact encode: the job's
                    # status is the truth for the binding, so it is left alone
                    # (and never reported as cancelled by this label).
                    continue
                cancelled_here = True
                self._detach_locked(job)
                if self._active.pop(job.key, None) is not None:
                    job.cancel.set()
            status = self._status.get(asset_id)
            if status is not None and cancelled_here and status.state in (
                ProxyWorkState.QUEUED,
                ProxyWorkState.GENERATING,
            ):
                self._set_status(
                    ProxyWorkStatus(asset_id, ProxyWorkState.CANCELLED)
                )
            elif (
                status is not None
                and status.state is ProxyWorkState.READY
                and self._binding_for_asset_locked(asset_id) is None
            ):
                # The verified artefact stays usable by any other consumer;
                # this consumer simply stopped asking for it.
                self._set_status(
                    ProxyWorkStatus(asset_id, ProxyWorkState.NOT_PROXIED)
                )
        self._pump()

    def _binding_for_asset_locked(self, asset_id: str) -> _Job | None:
        for job in self._by_binding.values():
            if any(key[1] == asset_id for key in job.interests):
                return job
        return None

    def cancel_scope(self, scope: str) -> None:
        """Drop one tab's proxy interests (its label is closing).

        Jobs still wanted by another tab keep running: closing a label never
        cancels shared work it no longer owns alone.
        """

        if not isinstance(scope, str) or not scope:
            raise ValueError("scope must be a non-empty string")
        cancelled: list[_Job] = []
        released_assets: list[str] = []
        with self._lock:
            for job in tuple(self._by_binding.values()):
                dropped = [
                    key for key in job.interests if key[0] == scope
                ]
                for key in dropped:
                    interest = job.interests.pop(key)
                    released_assets.append(interest.asset_id)
                if not dropped or job.interests:
                    continue
                self._detach_locked(job)
                job.cancel.set()
                cancelled.append(job)
            for asset_id in released_assets:
                current = self._status.get(asset_id)
                if current is None:
                    continue
                self._set_status(
                    ProxyWorkStatus(
                        asset_id,
                        (
                            ProxyWorkState.CANCELLED
                            if current.state
                            in (
                                ProxyWorkState.QUEUED,
                                ProxyWorkState.GENERATING,
                            )
                            else ProxyWorkState.NOT_PROXIED
                        ),
                    )
                )
        for job in cancelled:
            self._proxy_owner.mark_failed(
                job.binding,
                PROXY_GENERATION_CANCELLED,
            )
        self._pump()

    def invalidate_original(self, original_path: Path) -> None:
        """Drop every proxy of one original (its revision changed)."""

        dropped = self._proxy_owner.invalidate(original_path)
        normalized = _normalized(original_path)
        stale: list[ProxyWorkStatus] = []
        cancelled: list[_Job] = []
        with self._lock:
            for asset_id, status in tuple(self._status.items()):
                if status.state is ProxyWorkState.READY:
                    stale.append(
                        replace(
                            status,
                            state=ProxyWorkState.STALE,
                            proxy_revision=None,
                        )
                    )
            for job in tuple(self._by_binding.values()):
                if _normalized(job.binding.original_path) != normalized:
                    continue
                self._detach_locked(job)
                job.cancel.set()
                cancelled.append(job)
        for status in stale:
            self._set_status(status)
        del dropped, cancelled
        self._pump()

    def diagnostics(self) -> dict[str, int]:
        with self._lock:
            return {
                "queued": len(self._queue),
                "active": len(self._active),
                "bindings": len(self._by_binding),
                "started": self._started,
                "completed": self._completed,
                "failed": self._failed,
                "shared_requests": self._shared_requests,
                "released": self._released,
            }

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            jobs = list(self._by_binding.values())
            self._queue.clear()
            self._by_binding.clear()
            self._active.clear()
        for job in jobs:
            job.cancel.set()

    def _detach_locked(self, job: _Job) -> None:
        try:
            self._queue.remove(job)
        except ValueError:
            pass
        if self._by_binding.get(job.key) is job:
            del self._by_binding[job.key]

    def _pump(self) -> None:
        started: list[_Job] = []
        generating: list[ProxyWorkStatus] = []
        with self._lock:
            while self._queue and len(self._active) < self._max_active:
                job = self._queue.popleft()
                if job.cancel.is_set():
                    continue
                self._active[job.key] = job
                for interest in job.interests.values():
                    generating.append(
                        ProxyWorkStatus(
                            interest.asset_id,
                            ProxyWorkState.GENERATING,
                            trigger=interest.trigger,
                        )
                    )
                self._started += 1
                started.append(job)
        for status in generating:
            self._set_status(status)
        for job in started:
            self._spawn(lambda owned=job: self._run(owned))

    def _run(self, job: _Job) -> None:
        try:
            if job.cancel.is_set():
                raise ProxyGenerationError(PROXY_GENERATION_CANCELLED)
            plan = self._proxy_owner.plan(job.binding)
            if plan is None:
                raise ProxyGenerationError(
                    "proxy_generation_unavailable",
                    "no proxy cache directory is configured",
                )
            self._encoder(plan, job.cancel)
            record = self._proxy_owner.mark_ready(job.binding, plan.target_path)
        except ProxyGenerationError as error:
            self._finish_failed(job, error.code)
            return
        except BaseException:
            self._finish_failed(job, "proxy_generation_encode_failed")
            return
        with self._lock:
            self._active.pop(job.key, None)
            if self._by_binding.get(job.key) is job:
                del self._by_binding[job.key]
            cancelled = job.cancel.is_set()
            if not cancelled:
                self._completed += 1
            statuses = [
                (
                    ProxyWorkStatus(
                        interest.asset_id,
                        (
                            ProxyWorkState.CANCELLED
                            if cancelled
                            else ProxyWorkState.READY
                        ),
                        byte_size=record.byte_size,
                        proxy_revision=record.proxy_revision,
                        trigger=interest.trigger,
                    )
                )
                for interest in job.interests.values()
            ]
        for status in statuses:
            self._set_status(status)
        self._pump()

    def _finish_failed(self, job: _Job, code: str) -> None:
        self._proxy_owner.mark_failed(job.binding, code)
        with self._lock:
            self._active.pop(job.key, None)
            if self._by_binding.get(job.key) is job:
                del self._by_binding[job.key]
            self._failed += 1
            cancelled = job.cancel.is_set() or code == PROXY_GENERATION_CANCELLED
            statuses = [
                ProxyWorkStatus(
                    interest.asset_id,
                    (
                        ProxyWorkState.CANCELLED
                        if cancelled
                        else ProxyWorkState.FAILED
                    ),
                    failure=None if cancelled else code,
                    trigger=interest.trigger,
                )
                for interest in job.interests.values()
            ]
        for status in statuses:
            self._set_status(status)
        self._pump()

    def _ready_status(
        self,
        request: ProxyGenerationRequest,
        record: ProxyRecord,
    ) -> ProxyWorkStatus:
        return ProxyWorkStatus(
            request.asset_id,
            ProxyWorkState.READY,
            byte_size=record.byte_size,
            proxy_revision=record.proxy_revision,
            trigger=request.trigger,
        )

    def _set_status(self, status: ProxyWorkStatus) -> ProxyWorkStatus:
        with self._lock:
            self._status[status.asset_id] = status
            listeners = tuple(self._listeners)
        for listener in listeners:
            try:
                listener(status)
            except Exception:  # pragma: no cover - defensive boundary
                continue
        return status


def _default_encoder(plan: ProxyGenerationPlan, cancel: Event) -> None:
    generate_proxy_media(plan, cancel_event=cancel)


def _spawn_thread(target: Callable[[], None]) -> None:
    thread = Thread(target=target, name="movix-proxy-generation", daemon=True)
    thread.start()


def _normalized(path: Path) -> str:
    try:
        return str(Path(path).resolve(strict=False)).replace("\\", "/").lower()
    except OSError:  # pragma: no cover - defensive
        return str(path).replace("\\", "/").lower()


__all__ = [
    "DEFAULT_MAX_ACTIVE_PROXY_GENERATIONS",
    "ProxyEncoder",
    "ProxyGenerationRequest",
    "ProxyGenerationScheduler",
    "ProxyWorkState",
    "ProxyWorkStatus",
]
