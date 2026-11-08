"""Real playback feedback that can ask for a proxy the import missed.

Owner: ``movix.app``. Import-time prediction
(:mod:`movix.media.proxy_policy`) is a header-level guess: a source it called
lightweight can still turn out to be too slow to decode on this machine, and a
source it wanted a proxy for can already be fine. This module turns real Preview
deliveries into one bounded, explainable decision instead of trusting the guess.

It is a pure, clock-driven observer. It owns no timer, no thread and no decoder:

* the caller (the one ``AVPreviewCoordinator``) hands it the latency it already
  measures between issuing an authoritative demand and accepting that answer,
  together with the session-only proxy mode of the tab;
* samples of a demand that decoded a proxy are never evidence to create one (no
  self-feeding loop), and samples whose demand was cancelled, superseded or
  answered by another generation/revision never reach this owner at all;
* continuous playback and seeks are judged separately, because a frame budget
  cannot classify a random seek. A seek is judged against a multiple of the
  budget, playback against the sustained fraction of over-budget deliveries;
* one slow frame never triggers anything: a full window of samples is required
  and a single jump after a discontinuity (cold start, seek, source switch) is
  dropped instead of being counted as a slow frame;
* after a trigger the source is latched (and cooldown still applies) so a slow
  source cannot start a task storm; a media revision change or an explicit reset
  releases the latch.

Attribution is deliberately conservative: the coordinator reports this evidence
only for demands whose measured delivery is attributable to the source decode
path (one authoritative demand, its exact budget). When the runtime cannot
attribute a delay (compositor, effects, GUI present, audio device), no sample is
invented.
"""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from fractions import Fraction
from enum import Enum
from statistics import median

from movix.core import Time
from movix.media.proxy_policy import ProxyTriggerReason

DEFAULT_MAX_TRACKED_PROXY_SOURCES = 16
"""Hard bound of sources one Preview session may hold feedback state for."""


class ProxySampleKind(str, Enum):
    """How one delivery was obtained (they are judged differently)."""

    SEQUENTIAL = "sequential"
    SEEK = "seek"


@dataclass(frozen=True, slots=True)
class ProxyPlaybackSample:
    """One measured authoritative Preview delivery.

    ``observed_at`` is the caller's own monotonic clock (the same one Preview
    already owns) and is only used for the cooldown; this owner never reads wall
    clock time. ``demand_time`` is the Program time of the demand, which
    classifies a sample as continuous or as a jump.
    """

    asset_id: str
    media_revision: str
    observed_at: Time
    demand_time: Time
    latency: Time
    budget: Time
    playing: bool

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(self.media_revision, str) or not self.media_revision:
            raise ValueError("media_revision must be a non-empty string")
        for name in ("observed_at", "demand_time", "latency"):
            value = getattr(self, name)
            if not isinstance(value, Time):
                raise TypeError(f"{name} must be a Time")
        if self.latency < Time.zero():
            raise ValueError("latency must not be negative")
        if not isinstance(self.budget, Time) or self.budget <= Time.zero():
            raise ValueError("budget must be a positive Time")
        if not isinstance(self.playing, bool):
            raise TypeError("playing must be a boolean")


@dataclass(frozen=True, slots=True)
class ProxyFeedbackTuning:
    """First-version windows and thresholds of the playback feedback.

    The bounds are expressed against the edit-rate frame budget, so they follow
    the project instead of one machine:

    * ``sequential_window`` 12 deliveries - about 0.4 s at 30 fps: long enough
      that one slow frame is noise, short enough that a genuinely too-slow source
      is recognised in well under a second;
    * ``sequential_min_samples`` 10 and ``sequential_over_budget_samples`` 8 -
      at least 80 % of the window must exceed the frame budget, i.e. the source
      is *sustained* over budget rather than occasionally late;
    * ``seek_window`` 6 and ``seek_min_samples`` 5 with
      ``seek_slow_samples`` 4 - repeated interactions (scrub, seek, frame step)
      must be visibly slow most of the time;
    * ``seek_slow_factor`` 3 - a seek slower than three frames is a visible
      pause, while an exact seek of a short-GOP source is a small multiple of
      one frame;
    * ``warmup_samples`` 1 - the first delivery after a discontinuity is cold by
      definition (new decoder run, first GOP, cache miss) and is classified
      instead of being counted as a slow frame;
    * ``cooldown`` 2 s on the Preview owner's own clock bounds repeated triggers
      after a reset, and the latch holds until the revision or the policy
      changes.

    Replacement condition: replaced when real measurements show a systematic
    false positive/negative. These are engineering bounds of the first version,
    not a performance guarantee.
    """

    sequential_window: int = 12
    sequential_min_samples: int = 10
    sequential_over_budget_samples: int = 8
    seek_window: int = 6
    seek_min_samples: int = 5
    seek_slow_samples: int = 4
    seek_slow_factor: int = 3
    warmup_samples: int = 1
    cooldown: Time = Time(2, 1)
    max_sources: int = DEFAULT_MAX_TRACKED_PROXY_SOURCES

    def __post_init__(self) -> None:
        for name in (
            "sequential_window",
            "sequential_min_samples",
            "sequential_over_budget_samples",
            "seek_window",
            "seek_min_samples",
            "seek_slow_samples",
            "seek_slow_factor",
            "warmup_samples",
            "max_sources",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be positive")
        if self.sequential_min_samples > self.sequential_window:
            raise ValueError("sequential_min_samples must fit the window")
        if self.sequential_over_budget_samples > self.sequential_window:
            raise ValueError(
                "sequential_over_budget_samples must fit the window"
            )
        if self.seek_min_samples > self.seek_window:
            raise ValueError("seek_min_samples must fit the window")
        if self.seek_slow_samples > self.seek_window:
            raise ValueError("seek_slow_samples must fit the window")
        if not isinstance(self.cooldown, Time):
            raise TypeError("cooldown must be a Time")
        if self.cooldown < Time.zero():
            raise ValueError("cooldown must not be negative")


DEFAULT_PROXY_FEEDBACK_TUNING = ProxyFeedbackTuning()


@dataclass(frozen=True, slots=True)
class ProxyFeedbackTrigger:
    """One explainable "this source really is too slow" decision."""

    asset_id: str
    media_revision: str
    reason: ProxyTriggerReason
    samples: int
    median_latency: Time
    budget: Time

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(self.media_revision, str) or not self.media_revision:
            raise ValueError("media_revision must be a non-empty string")
        if self.reason not in (
            ProxyTriggerReason.SUSTAINED_OVER_BUDGET,
            ProxyTriggerReason.SLOW_SEEK,
        ):
            raise ValueError("a feedback trigger has a feedback reason")
        if self.samples < 1:
            raise ValueError("samples must be positive")
        for name in ("median_latency", "budget"):
            value = getattr(self, name)
            if not isinstance(value, Time):
                raise TypeError(f"{name} must be a Time")


@dataclass(slots=True)
class _SourceEvidence:
    revision: str
    sequential: deque[tuple[bool, Time]] = field(default_factory=deque)
    seek: deque[tuple[bool, Time]] = field(default_factory=deque)
    warmup_remaining: int = 0
    last_demand_time: Time | None = None
    latched: bool = False
    last_trigger_at: Time | None = None
    samples: int = 0


class ProxyPlaybackFeedbackObserver:
    """Bounded, latch-and-cooldown evidence of real original-path playback."""

    def __init__(
        self,
        tuning: ProxyFeedbackTuning = DEFAULT_PROXY_FEEDBACK_TUNING,
    ) -> None:
        if not isinstance(tuning, ProxyFeedbackTuning):
            raise TypeError("tuning must be a ProxyFeedbackTuning")
        self._tuning = tuning
        self._sources: OrderedDict[str, _SourceEvidence] = OrderedDict()
        # Per-source cooldown survives an explicit reset, so a generation that
        # failed cannot be re-requested every window.
        self._cooldowns: OrderedDict[str, tuple[str, Time]] = OrderedDict()
        self._accepted = 0
        self._discarded = 0
        self._triggers = 0

    @property
    def tuning(self) -> ProxyFeedbackTuning:
        return self._tuning

    def classify(self, sample: ProxyPlaybackSample) -> ProxySampleKind:
        """Whether one delivery continues playback or follows a jump."""

        evidence = self._sources.get(sample.asset_id)
        previous = None if evidence is None else evidence.last_demand_time
        if not sample.playing or previous is None:
            return ProxySampleKind.SEEK
        delta = abs(sample.demand_time.to_fraction() - previous.to_fraction())
        # One frame step is exactly the budget; allow half a frame of slack so a
        # slightly uneven clock still reads as continuous playback, while a real
        # jump (a seek, a scrub, a new position) never does.
        tolerance = sample.budget.to_fraction() * Fraction(3, 2)
        if delta <= tolerance:
            return ProxySampleKind.SEQUENTIAL
        return ProxySampleKind.SEEK

    def note_sample(
        self,
        sample: ProxyPlaybackSample,
    ) -> ProxyFeedbackTrigger | None:
        """Record one delivery; return a trigger when the source is sustained slow."""

        if not isinstance(sample, ProxyPlaybackSample):
            raise TypeError("sample must be a ProxyPlaybackSample")
        evidence = self._sources.get(sample.asset_id)
        if evidence is None:
            evidence = _SourceEvidence(revision=sample.media_revision)
            self._remember(sample.asset_id, evidence)
        if evidence.revision != sample.media_revision:
            # A changed original is different media: old evidence and the latch
            # can never decide for the new revision.
            evidence = _SourceEvidence(revision=sample.media_revision)
            self._remember(sample.asset_id, evidence)
        kind = self.classify(sample)
        previous = evidence.last_demand_time
        evidence.last_demand_time = sample.demand_time
        if evidence.latched:
            evidence.samples += 1
            self._discarded += 1
            return None
        if kind is ProxySampleKind.SEEK:
            # A jump ends the continuous window; the next continuous delivery
            # is a cold decoder run, so it is classified instead of counted.
            evidence.sequential.clear()
            evidence.warmup_remaining = self._tuning.warmup_samples
            if previous is None:
                # The very first delivery of a source is always a cold open: it
                # says nothing about this source's steady-state seek latency.
                evidence.samples += 1
                self._discarded += 1
                return None
        elif evidence.warmup_remaining > 0:
            evidence.warmup_remaining -= 1
            evidence.samples += 1
            self._discarded += 1
            return None
        evidence.samples += 1
        self._accepted += 1
        if kind is ProxySampleKind.SEQUENTIAL:
            window = evidence.sequential
            window.append(
                (sample.latency > sample.budget, sample.latency)
            )
            while len(window) > self._tuning.sequential_window:
                window.popleft()
            if (
                len(window) >= self._tuning.sequential_min_samples
                and sum(1 for over, _ in window if over)
                >= self._tuning.sequential_over_budget_samples
            ):
                return self._latch_and_trigger(
                    sample,
                    evidence,
                    ProxyTriggerReason.SUSTAINED_OVER_BUDGET,
                    window,
                )
            return None
        slow_limit = Time.seconds(
            sample.budget.to_fraction() * self._tuning.seek_slow_factor
        )
        window = evidence.seek
        window.append((sample.latency >= slow_limit, sample.latency))
        while len(window) > self._tuning.seek_window:
            window.popleft()
        if (
            len(window) >= self._tuning.seek_min_samples
            and sum(1 for slow, _ in window if slow)
            >= self._tuning.seek_slow_samples
        ):
            return self._latch_and_trigger(
                sample,
                evidence,
                ProxyTriggerReason.SLOW_SEEK,
                window,
            )
        return None

    def is_latched(self, asset_id: str) -> bool:
        evidence = self._sources.get(asset_id)
        return bool(evidence is not None and evidence.latched)

    def reset_source(self, asset_id: str) -> None:
        """Forget one source's evidence and latch (policy or revision change)."""

        self._sources.pop(asset_id, None)

    def forget_scope(self, asset_ids: Iterable[str]) -> None:
        """Forget several sources at once (a closing label)."""

        for asset_id in asset_ids:
            self._sources.pop(asset_id, None)
            self._cooldowns.pop(asset_id, None)

    def diagnostics(self) -> dict[str, int]:
        return {
            "sources": len(self._sources),
            "accepted_samples": self._accepted,
            "discarded_samples": self._discarded,
            "triggers": self._triggers,
        }

    def _remember(self, asset_id: str, evidence: _SourceEvidence) -> None:
        self._sources[asset_id] = evidence
        self._sources.move_to_end(asset_id)
        while len(self._sources) > self._tuning.max_sources:
            self._sources.popitem(last=False)

    def _latch_and_trigger(
        self,
        sample: ProxyPlaybackSample,
        evidence: _SourceEvidence,
        reason: ProxyTriggerReason,
        window: deque[tuple[bool, Time]],
    ) -> ProxyFeedbackTrigger | None:
        cooldown = self._cooldowns.get(sample.asset_id)
        if (
            cooldown is not None
            and cooldown[0] == sample.media_revision
            and sample.observed_at - cooldown[1] < self._tuning.cooldown
        ):
            return None
        evidence.latched = True
        evidence.last_trigger_at = sample.observed_at
        self._cooldowns[sample.asset_id] = (
            sample.media_revision,
            sample.observed_at,
        )
        self._cooldowns.move_to_end(sample.asset_id)
        while len(self._cooldowns) > self._tuning.max_sources:
            self._cooldowns.popitem(last=False)
        latencies = [latency.to_fraction() for _flag, latency in window]
        samples = len(window)
        evidence.sequential.clear()
        evidence.seek.clear()
        self._triggers += 1
        return ProxyFeedbackTrigger(
            asset_id=sample.asset_id,
            media_revision=sample.media_revision,
            reason=reason,
            samples=samples,
            median_latency=Time.seconds(median(latencies)),
            budget=sample.budget,
        )


__all__ = [
    "DEFAULT_MAX_TRACKED_PROXY_SOURCES",
    "DEFAULT_PROXY_FEEDBACK_TUNING",
    "ProxyFeedbackTrigger",
    "ProxyFeedbackTuning",
    "ProxyPlaybackFeedbackObserver",
    "ProxyPlaybackSample",
    "ProxySampleKind",
]
