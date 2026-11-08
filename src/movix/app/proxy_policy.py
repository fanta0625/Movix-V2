"""Session-only proxy policy of one consumer (``auto``/``force``/``off``).

Owner: ``movix.app``. This is the one place that answers "should this Asset have
a runtime proxy, and does this consumer want to use one?":

* the *mode* is a session-only per (label, Asset) preference. It never enters
  the Project, history, dirty state, revision, recovery or Export, and it is
  dropped when the label closes;
* the import prediction (:func:`movix.media.proxy_policy.evaluate_proxy_trigger`)
  is evaluated from header-level facts only - no full scan and no import-time
  benchmark;
* real playback feedback (``movix.app.proxy_feedback``) may ask for a proxy that
  the prediction missed, but never for a demand that already decoded a proxy;
* asking for a proxy goes through the single existing
  :class:`~movix.app.proxy_generation.ProxyGenerationScheduler`; this owner is
  not a second scheduler, resolver, clock or decoder. Switching a consumer off
  withdraws only its own interest, so shared work of another label keeps going;
* the encode raster decision stays in ``movix.media.proxy.plan_proxy_spec`` and
  every encode is still verified by the resolver before it is ever used.

A generated proxy is never "in use" by definition: the resolver decides which
file a demand decodes, and only a verified proxy may become the source.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from threading import RLock

from movix.media.proxy import (
    ProxyMediaOwner,
    ProxySpecPlan,
    plan_proxy_spec,
)
from movix.media.proxy_policy import (
    DEFAULT_PROXY_TRIGGER_POLICY,
    ProxyMode,
    ProxySourceFacts,
    ProxyTriggerDecision,
    ProxyTriggerPolicy,
    ProxyTriggerReason,
    evaluate_proxy_trigger,
)

from .proxy_feedback import (
    DEFAULT_PROXY_FEEDBACK_TUNING,
    ProxyFeedbackTrigger,
    ProxyFeedbackTuning,
    ProxyPlaybackFeedbackObserver,
    ProxyPlaybackSample,
)
from .proxy_generation import (
    ProxyGenerationRequest,
    ProxyGenerationScheduler,
    ProxyWorkStatus,
)
from .runtime_decode_source import DecodeStreamFacts

DEFAULT_MAX_TRACKED_PROXY_POLICY_ENTRIES = 256
"""Bound of session policy entries one application session keeps."""


@dataclass(frozen=True, slots=True)
class ProxySourceContext:
    """Everything one consumer knows about the source it is asking about.

    It is built from the quick media observation (or an already recorded one),
    so every field is available without a full scan. Nothing here is persisted.
    """

    scope: str
    asset_id: str
    original_path: Path
    media_revision: str
    coded_width: int
    coded_height: int
    pixel_aspect_ratio: Fraction = Fraction(1)
    rotation_degrees_cw: int = 0
    declared_frame_rate: Fraction | None = None
    frame_rate_proven: bool = False
    codec: str | None = None
    bit_depth: int | None = None
    chroma_subsampling: str | None = None
    color_transfer: str | None = None
    hardware_decode_available: bool | None = None
    measured_hardware_speedup: Fraction | None = None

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
        if not isinstance(self.pixel_aspect_ratio, Fraction) or isinstance(
            self.pixel_aspect_ratio, bool
        ):
            raise TypeError("pixel_aspect_ratio must be an exact Fraction")
        if self.pixel_aspect_ratio <= 0:
            raise ValueError("pixel_aspect_ratio must be positive")
        if self.rotation_degrees_cw not in (0, 90, 180, 270):
            raise ValueError("display rotation must be 0, 90, 180 or 270")
        if not isinstance(self.frame_rate_proven, bool):
            raise TypeError("frame_rate_proven must be a boolean")

    def source_facts(self) -> ProxySourceFacts:
        """The prediction input of this source (pure, header-level facts)."""

        return ProxySourceFacts(
            coded_width=self.coded_width,
            coded_height=self.coded_height,
            declared_frame_rate=self.declared_frame_rate,
            frame_rate_proven=self.frame_rate_proven,
            pixel_aspect_ratio=self.pixel_aspect_ratio,
            rotation_degrees_cw=self.rotation_degrees_cw,
            codec=self.codec,
            bit_depth=self.bit_depth,
            chroma_subsampling=self.chroma_subsampling,
            color_transfer=self.color_transfer,
            hardware_decode_available=self.hardware_decode_available,
            measured_hardware_speedup=self.measured_hardware_speedup,
        )

    def spec_plan(self) -> ProxySpecPlan:
        """The exact proxy raster plan of this source (raster rule only)."""

        return plan_proxy_spec(
            self.coded_width,
            self.coded_height,
            rotation_degrees_cw=self.rotation_degrees_cw,
            pixel_aspect_ratio=self.pixel_aspect_ratio,
        )


@dataclass(frozen=True, slots=True)
class ProxyPolicyChange:
    """One session policy change a consumer must re-read its demand for."""

    scope: str
    asset_id: str
    mode: ProxyMode
    epoch: int


@dataclass(frozen=True, slots=True)
class ProxyPolicySnapshot:
    """Diagnostic view of one Asset's session proxy policy."""

    scope: str
    asset_id: str
    mode: ProxyMode
    decision: ProxyTriggerDecision | None = None
    requested_reason: str | None = None
    rejection: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.mode, ProxyMode):
            raise TypeError("mode must be a ProxyMode")


@dataclass(slots=True)
class _Entry:
    mode: ProxyMode = ProxyMode.AUTO
    decision: ProxyTriggerDecision | None = None
    requested_reason: str | None = None
    rejection: str | None = None


class ProxyPolicyOwner:
    """The one session proxy policy, prediction and feedback composition."""

    def __init__(
        self,
        proxy_owner: ProxyMediaOwner,
        scheduler: ProxyGenerationScheduler | Callable[[], ProxyGenerationScheduler],
        *,
        trigger_policy: ProxyTriggerPolicy = DEFAULT_PROXY_TRIGGER_POLICY,
        feedback_tuning: ProxyFeedbackTuning = DEFAULT_PROXY_FEEDBACK_TUNING,
    ) -> None:
        if not isinstance(proxy_owner, ProxyMediaOwner):
            raise TypeError("proxy_owner must be a ProxyMediaOwner")
        if isinstance(scheduler, ProxyGenerationScheduler):
            provider = lambda: scheduler  # noqa: E731 - bound once, read per call
        elif callable(scheduler):
            provider = scheduler
        else:
            raise TypeError(
                "scheduler must be a ProxyGenerationScheduler or a provider"
            )
        if not isinstance(trigger_policy, ProxyTriggerPolicy):
            raise TypeError("trigger_policy must be a ProxyTriggerPolicy")
        if not isinstance(feedback_tuning, ProxyFeedbackTuning):
            raise TypeError("feedback_tuning must be a ProxyFeedbackTuning")
        self._lock = RLock()
        self._proxy_owner = proxy_owner
        self._scheduler_provider = provider
        self._policy = trigger_policy
        self._entries: OrderedDict[tuple[str, str], _Entry] = OrderedDict()
        self._feedback = ProxyPlaybackFeedbackObserver(feedback_tuning)
        self._listeners: list[Callable[[ProxyPolicyChange], None]] = []
        self._epoch = 0
        self._predictions = 0
        self._requests = 0

    @property
    def proxy_owner(self) -> ProxyMediaOwner:
        return self._proxy_owner

    @property
    def scheduler(self) -> ProxyGenerationScheduler:
        """The one generation scheduler this policy asks (never a second one).

        The composition root supplies a provider so the Workspace's single
        scheduler instance is always the one consulted, even if the workspace
        assembles it after the policy.
        """

        scheduler = self._scheduler_provider()
        if not isinstance(scheduler, ProxyGenerationScheduler):
            raise TypeError(
                "the scheduler provider must return a ProxyGenerationScheduler"
            )
        return scheduler

    @property
    def policy(self) -> ProxyTriggerPolicy:
        return self._policy

    @property
    def feedback(self) -> ProxyPlaybackFeedbackObserver:
        return self._feedback

    @property
    def epoch(self) -> int:
        """Changes whenever a consumer's decode policy changed."""

        with self._lock:
            return self._epoch

    # ---- session mode -----------------------------------------------------

    def mode_for(self, scope: str, asset_id: str) -> ProxyMode:
        """Return the session policy of one (label, Asset); default ``AUTO``."""

        _require_token(scope, "scope")
        _require_token(asset_id, "asset_id")
        with self._lock:
            entry = self._entries.get((scope, asset_id))
        return ProxyMode.AUTO if entry is None else entry.mode

    def set_mode(
        self,
        scope: str,
        asset_id: str,
        mode: ProxyMode,
        *,
        context: ProxySourceContext | None = None,
    ) -> ProxyPolicyChange:
        """Select ``auto``/``force``/``off`` for one (label, Asset).

        ``force`` overrides the import prediction and queues the proxy when the
        source can be encoded at all; ``off`` withdraws this consumer's request
        and interest without deleting an existing artefact or cancelling work
        another label still wants.
        """

        _require_token(scope, "scope")
        _require_token(asset_id, "asset_id")
        if not isinstance(mode, ProxyMode):
            raise TypeError("mode must be a ProxyMode")
        if context is not None and (
            context.scope != scope or context.asset_id != asset_id
        ):
            raise ValueError("context must describe the same scope and asset")
        with self._lock:
            entry = self._entry_locked(scope, asset_id)
            previous = entry.mode
            entry.mode = mode
            if mode is ProxyMode.OFF:
                entry.decision = None
                entry.requested_reason = None
                entry.rejection = None
            self._epoch += 1
            epoch = self._epoch
        if mode is ProxyMode.OFF:
            self._feedback.reset_source(asset_id)
            self.scheduler.release(scope, asset_id)
        elif context is not None:
            self.note_source(context)
        change = ProxyPolicyChange(scope, asset_id, mode, epoch)
        self._notify(change, previous=previous)
        return change

    def release_scope(self, scope: str) -> None:
        """Drop one label's whole proxy policy (its label is closing)."""

        _require_token(scope, "scope")
        with self._lock:
            keys = [key for key in self._entries if key[0] == scope]
            asset_ids = {key[1] for key in keys}
            for key in keys:
                del self._entries[key]
            self._epoch += 1
        self._feedback.forget_scope(asset_ids)
        self.scheduler.cancel_scope(scope)

    # ---- import prediction and playback feedback --------------------------

    def note_source(self, context: ProxySourceContext) -> ProxyTriggerDecision:
        """Predict one source and queue a proxy when policy says it is wanted."""

        if not isinstance(context, ProxySourceContext):
            raise TypeError("context must be a ProxySourceContext")
        mode = self.mode_for(context.scope, context.asset_id)
        decision = evaluate_proxy_trigger(
            context.source_facts(),
            mode=mode,
            policy=self._policy,
        )
        with self._lock:
            self._predictions += 1
            entry = self._entry_locked(context.scope, context.asset_id)
            entry.decision = decision
            if mode is ProxyMode.OFF:
                entry.requested_reason = None
                entry.rejection = None
        if mode is ProxyMode.OFF:
            return decision
        if decision.generate:
            self._request(context, decision.reasons[0])
        else:
            # AUTO with a lightweight prediction: this consumer does not want
            # the proxy, so an interest it registered earlier is withdrawn (a
            # shared job of another label is untouched).
            self.scheduler.release(context.scope, context.asset_id)
            with self._lock:
                entry = self._entry_locked(context.scope, context.asset_id)
                entry.requested_reason = None
        return decision

    def note_playback_sample(
        self,
        sample: ProxyPlaybackSample,
        context: ProxySourceContext,
    ) -> ProxyFeedbackTrigger | None:
        """Feed one real original-path delivery; request a proxy if sustained.

        Only ``auto`` consumers reach this path, and only samples the caller
        proved were decoded from the original media. ``force`` already asked for
        the proxy and ``off`` never may, so neither is judged by performance.
        """

        if not isinstance(sample, ProxyPlaybackSample):
            raise TypeError("sample must be a ProxyPlaybackSample")
        if not isinstance(context, ProxySourceContext):
            raise TypeError("context must be a ProxySourceContext")
        if sample.asset_id != context.asset_id:
            return None
        if sample.media_revision != context.media_revision:
            return None
        if self.mode_for(context.scope, context.asset_id) is not ProxyMode.AUTO:
            return None
        trigger = self._feedback.note_sample(sample)
        if trigger is None:
            return None
        self._request(context, trigger.reason)
        return trigger

    def request_for(
        self,
        context: ProxySourceContext,
        *,
        reason: ProxyTriggerReason,
    ) -> ProxyWorkStatus | None:
        """Ask the one scheduler for this source's proxy (explicit consumer)."""

        if not isinstance(context, ProxySourceContext):
            raise TypeError("context must be a ProxySourceContext")
        if not isinstance(reason, ProxyTriggerReason):
            raise TypeError("reason must be a ProxyTriggerReason")
        if self.mode_for(context.scope, context.asset_id) is ProxyMode.OFF:
            return None
        return self._request(context, reason)

    # ---- projection -------------------------------------------------------

    def snapshot(self, scope: str, asset_id: str) -> ProxyPolicySnapshot:
        _require_token(scope, "scope")
        _require_token(asset_id, "asset_id")
        with self._lock:
            entry = self._entries.get((scope, asset_id))
            if entry is None:
                return ProxyPolicySnapshot(scope, asset_id, ProxyMode.AUTO)
            return ProxyPolicySnapshot(
                scope=scope,
                asset_id=asset_id,
                mode=entry.mode,
                decision=entry.decision,
                requested_reason=entry.requested_reason,
                rejection=entry.rejection,
            )

    def add_listener(self, listener: Callable[[ProxyPolicyChange], None]) -> None:
        if not callable(listener):
            raise TypeError("listener must be callable")
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def remove_listener(
        self, listener: Callable[[ProxyPolicyChange], None]
    ) -> None:
        with self._lock:
            try:
                self._listeners.remove(listener)
            except ValueError:
                return

    def diagnostics(self) -> dict[str, int]:
        with self._lock:
            return {
                "epoch": self._epoch,
                "entries": len(self._entries),
                "predictions": self._predictions,
                "requests": self._requests,
            }

    # ---- internals --------------------------------------------------------

    def _request(
        self,
        context: ProxySourceContext,
        reason: ProxyTriggerReason,
    ) -> ProxyWorkStatus | None:
        plan = context.spec_plan()
        if plan.spec is None:
            with self._lock:
                entry = self._entry_locked(context.scope, context.asset_id)
                entry.rejection = plan.rejection
                entry.requested_reason = None
            return None
        with self._lock:
            self._requests += 1
            entry = self._entry_locked(context.scope, context.asset_id)
            entry.rejection = None
            entry.requested_reason = reason.value
        return self.scheduler.request(
            ProxyGenerationRequest(
                scope=context.scope,
                asset_id=context.asset_id,
                original_path=context.original_path,
                media_revision=context.media_revision,
                spec=plan.spec,
                trigger=reason.value,
            )
        )

    def _entry_locked(self, scope: str, asset_id: str) -> _Entry:
        key = (scope, asset_id)
        entry = self._entries.get(key)
        if entry is None:
            entry = _Entry()
            self._entries[key] = entry
        self._entries.move_to_end(key)
        while len(self._entries) > DEFAULT_MAX_TRACKED_PROXY_POLICY_ENTRIES:
            self._entries.popitem(last=False)
        return entry

    def _notify(self, change: ProxyPolicyChange, *, previous: ProxyMode) -> None:
        del previous
        with self._lock:
            listeners = tuple(self._listeners)
        for listener in listeners:
            try:
                listener(change)
            except Exception:  # pragma: no cover - defensive boundary
                continue


def proxy_context_from_stream_facts(
    *,
    scope: str,
    target: object,
    stream: DecodeStreamFacts,
) -> ProxySourceContext:
    """Build the proxy policy context of one observed video stream.

    Used by the production consumers that already hold fresh stream facts
    (Media Panel admission and Preview admission), so the prediction, the spec
    plan and the scheduler request all describe the same source revision.
    """

    if not isinstance(stream, DecodeStreamFacts):
        raise TypeError("stream must be DecodeStreamFacts")
    return ProxySourceContext(
        scope=scope,
        asset_id=stream.asset_id,
        original_path=Path(target),
        media_revision=stream.media_revision,
        coded_width=stream.coded_width,
        coded_height=stream.coded_height,
        pixel_aspect_ratio=stream.pixel_aspect_ratio,
        rotation_degrees_cw=stream.display_rotation_degrees_cw,
        declared_frame_rate=stream.declared_frame_rate,
        frame_rate_proven=stream.frame_rate_mode == "constant",
        codec=stream.codec,
        bit_depth=stream.bit_depth,
        chroma_subsampling=stream.chroma_subsampling,
        color_transfer=stream.color_transfer,
    )


def _require_token(value: object, name: str) -> None:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")


__all__ = [
    "DEFAULT_MAX_TRACKED_PROXY_POLICY_ENTRIES",
    "ProxyPolicyChange",
    "ProxyPolicyOwner",
    "ProxyPolicySnapshot",
    "ProxySourceContext",
    "proxy_context_from_stream_facts",
]
