"""Background proxy generation for heavy sources.

Owner: ``movix.app``. This scheduler decides *when* a 4K-and-above source gets a
runtime proxy, runs the encoding off the UI thread, and projects one typed
status per Asset. It is deliberately thin:

* the proxy artefact, its metadata, its verified facts and its quota belong to
  :class:`~movix.media.proxy.ProxyMediaOwner`;
* original/proxy decode decisions belong to
  :class:`~movix.app.runtime_decode_source.RuntimeDecodeSourceResolver`;
* this module only owns the work queue, cancellation and the typed per-Asset
  status a Media Panel row displays.

Nothing here enters the Project, history, dirty, revision, recovery or Export:
a proxy is deletable derived media and a failure simply leaves the original in
use. Generation is single-flight per binding and bounded by an explicit active
limit, so importing several 4K clips cannot start several encoders at once.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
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
    proxy_spec_for,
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

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(self.state, ProxyWorkState):
            raise TypeError("state must be a ProxyWorkState")
        if self.state is ProxyWorkState.FAILED and not self.failure:
            raise ValueError("a failed proxy status carries a failure code")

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
    coded_width: int
    coded_height: int

    def __post_init__(self) -> None:
        for name in ("scope", "asset_id", "media_revision"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty string")
        object.__setattr__(self, "original_path", Path(self.original_path))
        for name in ("coded_width", "coded_height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be positive")

    @property
    def spec(self) -> ProxySpec | None:
        return proxy_spec_for(self.coded_width, self.coded_height)


@dataclass(frozen=True, slots=True)
class _Job:
    request: ProxyGenerationRequest
    binding: ProxyBinding
    cancel: Event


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
        self._status: dict[str, ProxyWorkStatus] = {}
        self._cancelled_scopes: set[str] = set()
        self._listeners: list[ProxyStatusListener] = []
        self._closed = False
        self._completed = 0
        self._failed = 0
        self._started = 0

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
        spec = request.spec
        if spec is None:
            return self._set_status(
                ProxyWorkStatus(request.asset_id, ProxyWorkState.NOT_PROXIED)
            )
        binding = ProxyBinding(
            request.original_path,
            request.media_revision,
            spec,
        )
        with self._lock:
            if self._closed:
                return self.status(request.asset_id)
            existing = self._status.get(request.asset_id)
            if existing is not None and existing.state in (
                ProxyWorkState.QUEUED,
                ProxyWorkState.GENERATING,
                ProxyWorkState.READY,
            ):
                # A ready proxy or an in-flight job for the same revision is
                # already the answer; a different revision is a new binding and
                # therefore a new job.
                if self._status_is_current(request, binding):
                    return existing
            self._cancelled_scopes.discard(request.scope)
            job = _Job(request, binding, Event())
            self._queue.append(job)
            self._proxy_owner.mark_generating(binding)
            status = ProxyWorkStatus(
                request.asset_id,
                ProxyWorkState.QUEUED,
            )
        self._set_status(status)
        self._pump()
        return status

    def _status_is_current(
        self,
        request: ProxyGenerationRequest,
        binding: ProxyBinding,
    ) -> bool:
        record = self._proxy_owner.record(binding)
        if record.state is ProxyState.READY:
            return True
        return any(
            job.binding.key == binding.key
            for job in list(self._queue) + list(self._active.values())
        )

    def cancel_scope(self, scope: str) -> None:
        """Cancel every queued/in-flight proxy of one tab scope."""

        if not isinstance(scope, str) or not scope:
            raise ValueError("scope must be a non-empty string")
        cancelled: list[_Job] = []
        with self._lock:
            self._cancelled_scopes.add(scope)
            remaining: deque[_Job] = deque()
            for job in self._queue:
                if job.request.scope == scope:
                    job.cancel.set()
                    cancelled.append(job)
                else:
                    remaining.append(job)
            self._queue = remaining
            for job in self._active.values():
                if job.request.scope == scope:
                    job.cancel.set()
                    cancelled.append(job)
        for job in cancelled:
            self._proxy_owner.mark_failed(
                job.binding,
                PROXY_GENERATION_CANCELLED,
            )
            self._set_status(
                ProxyWorkStatus(
                    job.request.asset_id,
                    ProxyWorkState.CANCELLED,
                )
            )

    def invalidate_original(self, original_path: Path) -> None:
        """Drop every proxy of one original (its revision changed)."""

        dropped = self._proxy_owner.invalidate(original_path)
        normalized = _normalized(original_path)
        stale: list[ProxyWorkStatus] = []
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
            remaining: deque[_Job] = deque()
            for job in self._queue:
                if _normalized(job.request.original_path) == normalized:
                    job.cancel.set()
                else:
                    remaining.append(job)
            self._queue = remaining
            for job in self._active.values():
                if _normalized(job.request.original_path) == normalized:
                    job.cancel.set()
        for status in stale:
            self._set_status(status)
        del dropped

    def diagnostics(self) -> dict[str, int]:
        with self._lock:
            return {
                "queued": len(self._queue),
                "active": len(self._active),
                "started": self._started,
                "completed": self._completed,
                "failed": self._failed,
            }

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            jobs = list(self._queue) + list(self._active.values())
            self._queue.clear()
        for job in jobs:
            job.cancel.set()

    def _pump(self) -> None:
        started: list[_Job] = []
        generating: list[ProxyWorkStatus] = []
        with self._lock:
            while self._queue and len(self._active) < self._max_active:
                job = self._queue.popleft()
                if job.cancel.is_set():
                    continue
                self._active[job.request.asset_id] = job
                generating.append(
                    ProxyWorkStatus(
                        job.request.asset_id,
                        ProxyWorkState.GENERATING,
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
        except BaseException as error:  # pragma: no cover - defensive
            self._finish_failed(job, "proxy_generation_encode_failed")
            del error
            return
        with self._lock:
            self._active.pop(job.request.asset_id, None)
            if job.cancel.is_set():
                status = ProxyWorkStatus(
                    job.request.asset_id,
                    ProxyWorkState.CANCELLED,
                )
            else:
                self._completed += 1
                status = ProxyWorkStatus(
                    job.request.asset_id,
                    ProxyWorkState.READY,
                    byte_size=record.byte_size,
                    proxy_revision=record.proxy_revision,
                )
        self._set_status(status)
        self._pump()

    def _finish_failed(self, job: _Job, code: str) -> None:
        self._proxy_owner.mark_failed(job.binding, code)
        with self._lock:
            self._active.pop(job.request.asset_id, None)
            self._failed += 1
            cancelled = job.cancel.is_set() or code == PROXY_GENERATION_CANCELLED
            status = ProxyWorkStatus(
                job.request.asset_id,
                (
                    ProxyWorkState.CANCELLED
                    if cancelled
                    else ProxyWorkState.FAILED
                ),
                failure=None if cancelled else code,
            )
        self._set_status(status)
        self._pump()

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
