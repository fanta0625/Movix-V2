"""Preview raster quality: user choice, monitor-derived base tier and the auto policy.

The Program canvas, Clip geometry and Program time stay the engineering truth;
a preview raster tier is only a derived **execution** parameter.  This module
owns the closed user choices, the exact width/height ratios each choice means,
the monitor-derived ceiling the automatic mode starts from, and the pure
adaptive controller that keeps interactive Preview inside its frame budget.

Nothing here is Project data: a tier, an observation window or a temporary
measurement never enters the Project, editing history, dirty state, recovery or
Export.  The controller has no Qt dependency and no wall clock of its own; the
existing Preview scheduler supplies an exact ``Time`` so the policy is
deterministic in tests and identical in the real application.

Why the three evidence signals exist:

* **request latency** is the formal processing cost of one Program Preview
  request: the exact ``Time`` between issuing the demand and accepting a frame
  of that demand.  It covers a slow decode, a slow conversion, a slow composite
  and a slow delivery, but *not* what the monitor does with the accepted
  picture afterwards.
* **display cost** is what the Qt display adapter measures for the same
  accepted frame: source ``QImage`` → ``QPixmap`` → smooth scale to the
  canvas physical size.  It is disjoint from the request latency (it starts
  where that ends) and it is the part of the per-frame burden that grows
  purely because the monitor got bigger, so a larger monitor can never look
  like free headroom.
* **backlog** is how many edit frames behind the transport the accepted picture
  is.  A pipeline that is so slow that no new frame arrives at all produces no
  latency sample, so latency alone would never react; the sustained backlog
  signal is what turns "no progress" into a downgrade.

All three only ever lower the tier while the user is interacting.  A paused,
settled monitor returns to the monitor-derived ceiling, which is the tier that
cannot be distinguished from the full raster on that display.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from movix.core import ProgramCanvas, Time


class PreviewQualityChoice(str, Enum):
    """The closed set of user preview quality choices.

    Every value means a **width and height ratio** of the Program canvas
    raster, never a pixel-count ratio: ``HALF`` renders ``width/2 x height/2``,
    i.e. a quarter of the pixels.
    """

    AUTO = "auto"
    FULL = "full"
    HALF = "half"
    QUARTER = "quarter"


PREVIEW_RASTER_SCALES: dict[PreviewQualityChoice, Fraction] = {
    PreviewQualityChoice.FULL: Fraction(1),
    PreviewQualityChoice.HALF: Fraction(1, 2),
    PreviewQualityChoice.QUARTER: Fraction(1, 4),
}
"""Exact raster scale of every manual choice (``AUTO`` is not a fixed scale)."""

PREVIEW_RASTER_TIERS: tuple[Fraction, ...] = (
    Fraction(1),
    Fraction(1, 2),
    Fraction(1, 4),
)
"""Every raster tier the automatic mode may pick, largest first."""

_COVER_TOLERANCE_PIXELS = 1
"""Rounding slack of the monitor size projection (widget → DPR → pixels)."""

_MANUAL_CHOICES = frozenset(PREVIEW_RASTER_SCALES)


def _round_half_up(value: Fraction) -> int:
    """Round an exact non-negative value the way the native raster path does."""

    return int(value + Fraction(1, 2))


def canvas_display_raster_size(canvas: ProgramCanvas) -> tuple[int, int]:
    """Return the canonical display raster size of one Program canvas.

    This is the size the shared compositor and the shared overlay stages use at
    the full tier: ``round(width_pixels × pixel_aspect_ratio) × height_pixels``.
    A preview tier scales that same exact extent, so a non-square canvas pixel
    aspect never changes the meaning of a tier.
    """

    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    return _scaled_raster_size(
        Fraction(canvas.width_pixels) * canvas.pixel_aspect_ratio,
        Fraction(canvas.height_pixels),
        Fraction(1),
    )


def preview_display_raster_size(
    canvas: ProgramCanvas,
    raster_scale: Fraction,
) -> tuple[int, int]:
    """Return the exact display raster size of one canvas at one preview tier."""

    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    _require_scale(raster_scale)
    return _scaled_raster_size(
        Fraction(canvas.width_pixels) * canvas.pixel_aspect_ratio,
        Fraction(canvas.height_pixels),
        raster_scale,
    )


def _scaled_raster_size(
    display_width: Fraction,
    display_height: Fraction,
    raster_scale: Fraction,
) -> tuple[int, int]:
    # The scale multiplies the exact extent before the single half-up rounding,
    # exactly like the native raster derivation, so Python and native always
    # agree on the delivered size.
    width = _round_half_up(display_width * raster_scale)
    height = _round_half_up(display_height * raster_scale)
    return max(1, width), max(1, height)


def _require_scale(raster_scale: Fraction) -> None:
    if not isinstance(raster_scale, Fraction) or isinstance(raster_scale, bool):
        raise TypeError("raster_scale must be an exact Fraction")
    if not Fraction(0) < raster_scale <= Fraction(1):
        raise ValueError("raster_scale must stay inside (0, 1]")


def auto_base_raster_scale(
    canvas_raster_size: tuple[int, int],
    monitor_display_size: tuple[int, int] | None,
) -> Fraction:
    """Return the ceiling tier the automatic mode starts from.

    The ceiling is the smallest tier whose raster still covers the physical
    pixels the monitor draws (canvas rect × device pixel ratio), so an automatic
    Preview never renders detail the display cannot show and never upsamples a
    smaller render either.  ``_COVER_TOLERANCE_PIXELS`` absorbs the double
    rounding of widget size → device pixel ratio → integer pixels, which would
    otherwise let a single pixel force the full raster.  Without a known monitor
    size the canonical raster is the only safe answer, which is also the
    long-standing behaviour for consumers that never report a display size.
    """

    for value in canvas_raster_size:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError("canvas_raster_size must be positive integers")
    if monitor_display_size is None:
        return PREVIEW_RASTER_TIERS[0]
    monitor_width, monitor_height = monitor_display_size
    for value in (monitor_width, monitor_height):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("monitor_display_size must be non-negative integers")
    if monitor_width <= 0 or monitor_height <= 0:
        return PREVIEW_RASTER_TIERS[0]
    canvas_width, canvas_height = canvas_raster_size
    # Smallest tier first: the first raster that still covers the display is
    # the ceiling, so an automatic Preview never renders detail the monitor
    # cannot show.
    minimum_width = monitor_width - _COVER_TOLERANCE_PIXELS
    minimum_height = monitor_height - _COVER_TOLERANCE_PIXELS
    for scale in reversed(PREVIEW_RASTER_TIERS):
        if (
            _round_half_up(Fraction(canvas_width) * scale) >= minimum_width
            and _round_half_up(Fraction(canvas_height) * scale) >= minimum_height
        ):
            return scale
    return PREVIEW_RASTER_TIERS[0]


_PreviewFrameKey = tuple[int, str, Time, Fraction]
"""Complete identity of one accepted Program Preview frame.

The four fields are the ones the Preview already uses to answer "is this the
frame of that demand": generation, clip identity, exact Program time and the
raster tier it was delivered in.  Two frames of one generation at two Program
times are different frames, so a per-frame measurement must name the exact
frame it belongs to; ``generation`` and the tier alone cannot separate them.
"""


@dataclass(frozen=True, slots=True)
class PreviewDisplayCost:
    """One monitor's own per-frame cost for one accepted Preview frame.

    The Qt display adapter measures the work it performs for exactly one
    accepted frame (source image → pixmap → smooth scale to the canvas
    physical size) and reports it with the complete identity of that frame.
    The value is session-only measurement data: it never enters the Project,
    history, dirty state, recovery or Export, and it is not a second clock or
    a second policy.

    ``canvas_pixels`` is the monitor geometry the cost was measured at (canvas
    rect × device pixel ratio, the same value the automatic ceiling uses), so a
    report produced at another window size can never be attributed to the
    current one.  ``cost`` is a wall-clock duration of that one call, never the
    interval between two events.  ``frame_key`` is what the automatic policy
    matches against the delivery it is still waiting to complete, so a report
    measured for one Program frame can never be added to another frame's
    request sample.
    """

    generation: int
    clip_id: str
    presentation_time: Time
    raster_scale: Fraction
    canvas_pixels: tuple[int, int]
    cost: Time

    @property
    def frame_key(self) -> _PreviewFrameKey:
        """Return the complete frame identity this measurement belongs to."""

        return (
            self.generation,
            self.clip_id,
            self.presentation_time,
            self.raster_scale,
        )

    def __post_init__(self) -> None:
        if (
            isinstance(self.generation, bool)
            or not isinstance(self.generation, int)
            or self.generation < 0
        ):
            raise ValueError("generation must be a non-negative integer")
        if not isinstance(self.clip_id, str) or not self.clip_id:
            raise ValueError("clip_id must be a non-empty string")
        if not isinstance(self.presentation_time, Time):
            raise TypeError("presentation_time must be a Time")
        _require_scale(self.raster_scale)
        if (
            not isinstance(self.canvas_pixels, tuple)
            or len(self.canvas_pixels) != 2
            or any(
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 0
                for value in self.canvas_pixels
            )
        ):
            raise ValueError(
                "canvas_pixels must be two non-negative integers"
            )
        if not isinstance(self.cost, Time):
            raise TypeError("cost must be a Time")
        if self.cost < Time.zero():
            raise ValueError("cost must not be negative")


@dataclass(frozen=True, slots=True)
class AutoPreviewQualityTuning:
    """Engineered thresholds of the automatic preview policy (session-only).

    The defaults are derived from the Preview frame budget rather than tuned to
    one machine:

    * ``sample_window`` requests of evidence are needed before either direction
      may move the tier, so one slow frame cannot change the picture quality;
    * ``over_budget_samples`` of those samples must exceed the budget before a
      downgrade, i.e. only a *sustained* overspend moves down;
    * ``sustain`` is the shortest time a backlog may persist before it counts as
      sustained, and ``backlog_frames`` is the smallest backlog that means the
      transport is visibly ahead of the picture;
    * ``headroom`` is the largest share of the frame budget the *current* tier
      may use and still qualify for the next larger one.  Adjacent raster tiers
      cost at most about twice each other in the measured Preview (a tier step
      roughly halves the delivered pixels but never halves the fixed decode
      cost), so half the budget is the largest threshold whose next step is
      predicted to stay inside the budget.  A frame that merely fits the budget
      is therefore *not* evidence of headroom: at 30 fps a 32 ms delivery uses
      96 % of the 33.3 ms budget and must not authorise a larger raster;
    * ``cooldown`` bounds how often the tier may change at all and
      ``upgrade_hold`` keeps a lowered tier stable a while longer, so an
      oscillating machine cannot flap between tiers;
    * ``settle`` is the quiet time after the last interaction before an idle
      monitor is allowed to restore the clear picture.
    """

    sample_window: int = 12
    over_budget_samples: int = 9
    backlog_frames: int = 2
    sustain: Time = Time(3, 20)
    cooldown: Time = Time(1, 4)
    upgrade_hold: Time = Time(3, 4)
    settle: Time = Time(1, 4)
    headroom: Fraction = Fraction(1, 2)

    def __post_init__(self) -> None:
        for name in ("sample_window", "over_budget_samples", "backlog_frames"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.over_budget_samples > self.sample_window:
            raise ValueError(
                "over_budget_samples must not exceed the sample window"
            )
        for name in ("sustain", "cooldown", "upgrade_hold", "settle"):
            value = getattr(self, name)
            if not isinstance(value, Time):
                raise TypeError(f"{name} must be a Time")
            if value < Time.zero():
                raise ValueError(f"{name} must not be negative")
        if not isinstance(self.headroom, Fraction) or isinstance(
            self.headroom, bool
        ):
            raise TypeError("headroom must be an exact Fraction")
        if not Fraction(0) < self.headroom < Fraction(1):
            raise ValueError("headroom must stay strictly inside (0, 1)")


class AutoPreviewQualityController:
    """Pure, clock-driven automatic preview raster policy.

    One instance belongs to one Preview session.  It is driven exclusively by
    ``observe_delivery``, ``observe_display_cost`` and ``tick`` calls from the
    existing Preview scheduler, never by a timer of its own and never by
    wall-clock time read here.
    """

    def __init__(
        self,
        *,
        budget: Time,
        tuning: AutoPreviewQualityTuning = AutoPreviewQualityTuning(),
    ) -> None:
        if not isinstance(budget, Time):
            raise TypeError("budget must be a Time")
        if budget <= Time.zero():
            raise ValueError("budget must be a positive Time")
        if not isinstance(tuning, AutoPreviewQualityTuning):
            raise TypeError("tuning must be an AutoPreviewQualityTuning")
        self._budget = budget
        self._tuning = tuning
        self._base = PREVIEW_RASTER_TIERS[0]
        self._scale = PREVIEW_RASTER_TIERS[0]
        self._samples: deque[Time] = deque(maxlen=tuning.sample_window)
        # The newest accepted delivery whose monitor cost is still expected,
        # together with the frame identity that delivery belongs to.  One slot
        # only: a bounded pairing, not a queue and not a clock.
        self._pending_delivery: tuple[
            Time, _PreviewFrameKey | None
        ] | None = None
        self._backlog_since: Time | None = None
        self._last_change_at: Time | None = None
        self._last_downgrade_at: Time | None = None

    @property
    def tuning(self) -> AutoPreviewQualityTuning:
        return self._tuning

    @property
    def budget(self) -> Time:
        return self._budget

    @property
    def base_scale(self) -> Fraction:
        return self._base

    @property
    def scale(self) -> Fraction:
        return self._scale

    @property
    def headroom_budget(self) -> Time:
        """Largest per-frame cost that still counts as upgrade headroom."""

        value = self._budget.to_fraction() * self._tuning.headroom
        return Time(value.numerator, value.denominator)

    def set_budget(self, budget: Time) -> None:
        """Adopt a new edit-rate frame budget; evidence is kept comparable."""

        if not isinstance(budget, Time) or budget <= Time.zero():
            raise ValueError("budget must be a positive Time")
        if budget == self._budget:
            return
        self._budget = budget
        self._clear_evidence()

    def set_base_scale(self, scale: Fraction, now: Time) -> None:
        """Adopt the monitor-derived ceiling and settle the idle picture."""

        _require_scale(scale)
        if not isinstance(now, Time):
            raise TypeError("now must be a Time")
        self._base = scale
        if self._scale > self._base:
            self._scale = self._base
            self._last_change_at = now
        # Evidence gathered at the previous geometry or ceiling says nothing
        # about the new one: a bigger monitor is not a faster machine.
        self._clear_evidence()

    def observe_delivery(
        self,
        latency: Time,
        *,
        frame_key: _PreviewFrameKey | None = None,
    ) -> None:
        """Record one formal request's processing cost (issue → accept).

        ``frame_key`` names the exact accepted frame this cost belongs to, so
        the monitor's own measurement of that frame can be added to the same
        sample and to no other. The sample is complete only once that report
        arrives (``observe_display_cost``). A delivery that never gets such a
        report — a frame the monitor rejected, a headless consumer or an
        already closed display — is committed as it is by the next
        ``observe_delivery`` or ``tick``, so no evidence is lost and no
        unbounded queue is created.
        """

        if not isinstance(latency, Time):
            raise TypeError("latency must be a Time")
        if latency < Time.zero():
            raise ValueError("latency must not be negative")
        self._commit_pending_delivery()
        self._pending_delivery = (latency, frame_key)

    def observe_display_cost(
        self,
        cost: Time,
        *,
        frame_key: _PreviewFrameKey | None = None,
    ) -> bool:
        """Attach the monitor's own cost to the delivery of the same frame.

        Returns whether the cost was attributed. ``False`` means the pending
        delivery names a different frame (a late report of an older frame, a
        repeated report of a frame whose sample was already committed) or there
        is no pending delivery at all, so such a report can neither rewrite
        current tier evidence nor consume the slot of the frame that is still
        open. A rejected report leaves the slot exactly as it was.
        """

        if not isinstance(cost, Time):
            raise TypeError("cost must be a Time")
        if cost < Time.zero():
            raise ValueError("cost must not be negative")
        pending = self._pending_delivery
        if pending is None:
            return False
        latency, pending_key = pending
        if pending_key != frame_key:
            return False
        self._pending_delivery = None
        self._append_sample(latency + cost)
        return True

    def discard_pending_delivery(self) -> None:
        """End the open delivery without recording a sample.

        A generation discontinuity cancels the work that delivery belonged
        to, so its request cost says nothing about the generation the Preview
        is now in: it must neither be completed by a late monitor report nor
        committed by a later ``tick``. The samples that are already complete
        describe the tier and the machine, not the superseded generation, so
        they are kept.
        """

        self._pending_delivery = None

    def _commit_pending_delivery(self) -> None:
        pending = self._pending_delivery
        if pending is None:
            return
        self._pending_delivery = None
        self._append_sample(pending[0])

    def _append_sample(self, cost: Time) -> None:
        self._samples.append(cost)

    def _clear_evidence(self) -> None:
        self._samples.clear()
        self._pending_delivery = None

    def tick(
        self,
        now: Time,
        *,
        interactive: bool,
        backlog_frames: int,
    ) -> Fraction:
        """Return the raster scale one scheduler wakeup resolves to."""

        if not isinstance(now, Time):
            raise TypeError("now must be a Time")
        if (
            isinstance(backlog_frames, bool)
            or not isinstance(backlog_frames, int)
            or backlog_frames < 0
        ):
            raise ValueError("backlog_frames must be a non-negative integer")
        self._commit_pending_delivery()
        if not interactive:
            self._backlog_since = None
            self._clear_evidence()
            if self._scale != self._base:
                self._scale = self._base
                self._last_change_at = now
            return self._scale
        sustained_backlog = self._sustained_backlog(now, backlog_frames)
        sustained_overspend = self._sustained_overspend()
        if sustained_backlog or sustained_overspend:
            if self._scale > PREVIEW_RASTER_TIERS[-1] and self._may_change(now):
                self._scale = self._next_smaller(self._scale)
                self._last_change_at = now
                self._last_downgrade_at = now
                self._clear_evidence()
                self._backlog_since = None
            return self._scale
        if self._headroom_available(now):
            self._scale = self._next_larger(self._scale)
            self._last_change_at = now
            self._clear_evidence()
            self._backlog_since = None
        return self._scale

    def _sustained_backlog(self, now: Time, backlog_frames: int) -> bool:
        if backlog_frames < self._tuning.backlog_frames:
            self._backlog_since = None
            return False
        if self._backlog_since is None:
            self._backlog_since = now
            return False
        return now - self._backlog_since >= self._tuning.sustain

    def _sustained_overspend(self) -> bool:
        if len(self._samples) < self._tuning.sample_window:
            return False
        return sum(
            1 for value in self._samples if value > self._budget
        ) >= self._tuning.over_budget_samples

    def _may_change(self, now: Time) -> bool:
        if self._last_change_at is None:
            return True
        return now - self._last_change_at >= self._tuning.cooldown

    def _headroom_available(self, now: Time) -> bool:
        if self._scale >= self._base:
            return False
        if len(self._samples) < self._tuning.sample_window:
            return False
        # A full window of *real* headroom: every sample must stay inside the
        # headroom share of the budget, not merely inside the budget.  Samples
        # between the two thresholds keep the tier where it is, which is the
        # hysteresis band that stops a two-tier flap between an upgrade and a
        # downgrade.
        threshold = self.headroom_budget
        if any(value > threshold for value in self._samples):
            return False
        if not self._may_change(now):
            return False
        if self._last_downgrade_at is not None and (
            now - self._last_downgrade_at < self._tuning.upgrade_hold
        ):
            return False
        return True

    @staticmethod
    def _next_smaller(scale: Fraction) -> Fraction:
        for candidate in PREVIEW_RASTER_TIERS:
            if candidate < scale:
                return candidate
        return scale

    @staticmethod
    def _next_larger(scale: Fraction) -> Fraction:
        for candidate in reversed(PREVIEW_RASTER_TIERS):
            if candidate > scale:
                return candidate
        return scale


def resolve_preview_raster_scale(
    choice: PreviewQualityChoice,
    *,
    controller: AutoPreviewQualityController | None = None,
) -> Fraction:
    """Resolve one user choice to the raster scale the demand must carry."""

    if not isinstance(choice, PreviewQualityChoice):
        raise TypeError("choice must be a PreviewQualityChoice")
    if choice is PreviewQualityChoice.AUTO:
        if controller is None:
            raise ValueError("the automatic choice requires its controller")
        return controller.scale
    return PREVIEW_RASTER_SCALES[choice]


__all__ = [
    "AutoPreviewQualityController",
    "AutoPreviewQualityTuning",
    "PREVIEW_RASTER_SCALES",
    "PREVIEW_RASTER_TIERS",
    "PreviewDisplayCost",
    "PreviewQualityChoice",
    "auto_base_raster_scale",
    "canvas_display_raster_size",
    "preview_display_raster_size",
    "resolve_preview_raster_scale",
]
