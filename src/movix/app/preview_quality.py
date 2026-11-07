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

Why the two evidence signals exist:

* **request latency** is the formal processing cost of one Program Preview
  request: the exact ``Time`` between issuing the demand and accepting a frame
  of that demand.  It covers a slow decode, a slow conversion, a slow composite
  and a slow delivery.
* **backlog** is how many edit frames behind the transport the accepted picture
  is.  A pipeline that is so slow that no new frame arrives at all produces no
  latency sample, so latency alone would never react; the sustained backlog
  signal is what turns "no progress" into a downgrade.

Both signals only ever lower the tier while the user is interacting.  A paused,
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
    headroom: Fraction = Fraction(3, 5)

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
    ``observe_delivery`` and ``tick`` calls from the existing Preview scheduler,
    never by a timer of its own and never by wall-clock time read here.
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
        self._samples: deque[bool] = deque(maxlen=tuning.sample_window)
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

    def set_budget(self, budget: Time) -> None:
        """Adopt a new edit-rate frame budget; evidence is kept comparable."""

        if not isinstance(budget, Time) or budget <= Time.zero():
            raise ValueError("budget must be a positive Time")
        if budget == self._budget:
            return
        self._budget = budget
        self._samples.clear()

    def set_base_scale(self, scale: Fraction, now: Time) -> None:
        """Adopt the monitor-derived ceiling and settle the idle picture."""

        _require_scale(scale)
        if not isinstance(now, Time):
            raise TypeError("now must be a Time")
        self._base = scale
        if self._scale > self._base:
            self._scale = self._base
            self._last_change_at = now
        self._samples.clear()

    def observe_delivery(self, latency: Time) -> None:
        """Record one formal request's processing cost (issue → accept)."""

        if not isinstance(latency, Time):
            raise TypeError("latency must be a Time")
        if latency < Time.zero():
            raise ValueError("latency must not be negative")
        self._samples.append(latency > self._budget)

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
        if not interactive:
            self._backlog_since = None
            self._samples.clear()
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
                self._samples.clear()
                self._backlog_since = None
            return self._scale
        if self._headroom_available(now):
            self._scale = self._next_larger(self._scale)
            self._last_change_at = now
            self._samples.clear()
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
        return sum(1 for value in self._samples if value) >= (
            self._tuning.over_budget_samples
        )

    def _may_change(self, now: Time) -> bool:
        if self._last_change_at is None:
            return True
        return now - self._last_change_at >= self._tuning.cooldown

    def _headroom_available(self, now: Time) -> bool:
        if self._scale >= self._base:
            return False
        if len(self._samples) < self._tuning.sample_window:
            return False
        if any(self._samples):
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
    "PreviewQualityChoice",
    "auto_base_raster_scale",
    "canvas_display_raster_size",
    "preview_display_raster_size",
    "resolve_preview_raster_scale",
]
