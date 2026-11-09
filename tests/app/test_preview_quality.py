"""Deterministic coverage of the session-only preview raster quality policy.

The policy is pure: it owns the closed user choices, the exact width/height
ratio projection and the adaptive tier decision, and it is driven only by the
exact ``Time`` the Preview scheduler supplies.  No Qt object, no wall clock and
no Project value takes part in any case below.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app import (
    PREVIEW_RASTER_SCALES,
    PREVIEW_RASTER_TIERS,
    AutoPreviewQualityController,
    AutoPreviewQualityTuning,
    PreviewDisplayCost,
    PreviewQualityChoice,
    auto_base_raster_scale,
    canvas_display_raster_size,
    preview_display_raster_size,
    resolve_preview_raster_scale,
)
from movix.core import ProgramCanvas, Time


def _controller(
    budget: Time = Time(1, 25),
    **overrides: object,
) -> AutoPreviewQualityController:
    tuning = AutoPreviewQualityTuning(**overrides)
    return AutoPreviewQualityController(
        budget=budget,
        tuning=tuning,
    )


def _feed(
    controller: AutoPreviewQualityController,
    latency: Time,
    now: Time,
    *,
    display: Time | None = None,
) -> Time:
    """Feed one full window of samples and return the window end.

    Only 1 ms of scheduler time passes per sample, so a fed window never also
    satisfies a cooldown by accident.  ``display`` feeds the monitor's own cost
    for the same frames, which the policy adds to the same sample.
    """

    window = controller.tuning.sample_window
    for _ in range(window):
        controller.observe_delivery(latency)
        if display is not None:
            assert controller.observe_display_cost(display)
        now = now + Time(1, 1_000)
    return now


def _all_over(controller: AutoPreviewQualityController, now: Time) -> Time:
    """Feed a full window of over-budget requests."""

    return _feed(controller, Time(1, 10), now)


def _all_clean(controller: AutoPreviewQualityController, now: Time) -> Time:
    """Feed a full window of requests with plenty of headroom."""

    return _feed(controller, Time(1, 100), now)


def _degraded_to_half(
    controller: AutoPreviewQualityController,
    now: Time,
) -> Time:
    """Bring a full-ceiling controller down to its half tier."""

    controller.set_base_scale(Fraction(1), now)
    now = _all_over(controller, now)
    assert controller.tick(
        now, interactive=True, backlog_frames=0
    ) == Fraction(1, 2)
    return now + controller.tuning.upgrade_hold


def test_manual_choices_are_width_and_height_ratios() -> None:
    assert PREVIEW_RASTER_SCALES[PreviewQualityChoice.FULL] == Fraction(1)
    assert PREVIEW_RASTER_SCALES[PreviewQualityChoice.HALF] == Fraction(1, 2)
    assert PREVIEW_RASTER_SCALES[PreviewQualityChoice.QUARTER] == Fraction(1, 4)
    # 1/2 is half the width and half the height, i.e. a quarter of the pixels,
    # and never a quarter of the width.
    canvas = ProgramCanvas(3_840, 2_088, Fraction(1))
    assert preview_display_raster_size(
        canvas, PREVIEW_RASTER_SCALES[PreviewQualityChoice.HALF]
    ) == (1_920, 1_044)
    assert preview_display_raster_size(
        canvas, PREVIEW_RASTER_SCALES[PreviewQualityChoice.QUARTER]
    ) == (960, 522)
    assert canvas_display_raster_size(canvas) == (3_840, 2_088)


def test_preview_raster_size_applies_the_exact_canvas_pixel_aspect() -> None:
    canvas = ProgramCanvas(720, 576, Fraction(4, 3))
    # The canonical raster is round(720 * 4/3) = 960 wide; the half tier scales
    # the exact extent before the single rounding, exactly like the native path.
    assert canvas_display_raster_size(canvas) == (960, 576)
    assert preview_display_raster_size(canvas, Fraction(1, 2)) == (480, 288)
    assert preview_display_raster_size(canvas, Fraction(1, 4)) == (240, 144)


@pytest.mark.parametrize("scale", [Fraction(0), Fraction(-1, 2), Fraction(3, 2)])
def test_preview_raster_size_rejects_scales_outside_the_supported_range(
    scale: Fraction,
) -> None:
    canvas = ProgramCanvas(1_920, 1_080, Fraction(1))
    with pytest.raises(ValueError):
        preview_display_raster_size(canvas, scale)


def test_auto_ceiling_covers_the_monitor_without_upscaling_the_render() -> None:
    canvas = (3_840, 2_088)
    # No monitor size: the canonical raster is the only safe ceiling.
    assert auto_base_raster_scale(canvas, None) == Fraction(1)
    assert auto_base_raster_scale(canvas, (0, 0)) == Fraction(1)
    # A Program Monitor keeps the canvas aspect, so a 1080p-class monitor rect
    # for this canvas is about 1920 x 1044 and the half raster still covers it.
    assert auto_base_raster_scale(canvas, (1_920, 1_044)) == Fraction(1, 2)
    assert auto_base_raster_scale(canvas, (1_280, 696)) == Fraction(1, 2)
    # A small window is satisfied by a quarter raster.
    assert auto_base_raster_scale(canvas, (960, 522)) == Fraction(1, 4)
    # A display larger than the canvas never asks for more than the canvas.
    assert auto_base_raster_scale((640, 360), (1_920, 1_080)) == Fraction(1)
    # Both axes must be covered: a tall rect alone cannot accept a half raster.
    assert auto_base_raster_scale(canvas, (1_920, 2_088)) == Fraction(1)
    # One pixel of projection slack does not force the full raster.
    assert auto_base_raster_scale(canvas, (1_921, 1_045)) == Fraction(1, 2)


def test_auto_starts_from_the_ceiling_and_ignores_a_single_slow_request() -> None:
    controller = _controller()
    controller.set_base_scale(Fraction(1, 2), Time.zero())
    now = Time.zero()
    assert controller.scale == Fraction(1, 2)
    controller.observe_delivery(Time(1, 2))
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(
        1, 2
    )
    # One frame may never move the tier: sustained evidence is required.
    for _ in range(controller.tuning.sample_window - 1):
        controller.observe_delivery(Time(1, 100))
        now = now + Time(1, 25)
    assert controller.scale == Fraction(1, 2)


def test_sustained_overspend_steps_down_one_tier_and_respects_the_cooldown() -> None:
    controller = _controller()
    controller.set_base_scale(Fraction(1), Time.zero())
    now = _all_over(controller, Time.zero())
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(
        1, 2
    )
    # Evidence was consumed by the change; the same over-budget window cannot
    # immediately take another step before the cooldown elapses.
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(
        1, 2
    )
    now = _all_over(controller, now)
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(
        1, 2
    ), "a change inside the cooldown window must not happen"
    now = now + controller.tuning.cooldown
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(
        1, 4
    )
    # The smallest tier is a hard floor.
    now = _all_over(controller, now)
    now = now + controller.tuning.cooldown
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(
        1, 4
    )


def test_sustained_backlog_downgrades_even_without_any_delivered_frame() -> None:
    controller = _controller()
    controller.set_base_scale(Fraction(1), Time.zero())
    now = Time.zero()
    assert controller.tick(now, interactive=True, backlog_frames=5) == Fraction(1)
    # The backlog must persist for the whole sustain window before it counts.
    now = now + controller.tuning.sustain
    assert controller.tick(now, interactive=True, backlog_frames=5) == Fraction(
        1, 2
    )
    # A single recovered scheduler wakeup clears the pending backlog window.
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1, 2)


def test_headroom_upgrades_toward_the_ceiling_only_after_the_hold_window() -> None:
    controller = _controller()
    controller.set_base_scale(Fraction(1), Time.zero())
    now = _all_over(controller, Time.zero())
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(
        1, 2
    )
    now = _all_clean(controller, now)
    # Inside the upgrade hold the lowered tier stays stable.
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1, 2)
    now = now + controller.tuning.upgrade_hold
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1)
    # Never above the monitor-derived ceiling.
    now = _all_clean(controller, now)
    now = now + controller.tuning.upgrade_hold
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1)


def test_a_delivery_that_only_just_fits_the_budget_is_not_headroom() -> None:
    """30 fps, 32 ms: 96 % of the budget is not room to grow.

    This is the reported regression.  Twelve consecutive 32 ms deliveries fit
    the 33.3 ms frame budget, so the old evidence accepted them as headroom and
    stepped from 1/2 to the full raster on a monitor that had just doubled its
    physical pixels.  Nothing but the budget itself may decide that.
    """

    controller = _controller(budget=Time(1, 30))
    assert controller.headroom_budget == Time(1, 60)
    now = _degraded_to_half(controller, Time.zero())
    now = _feed(controller, Time(32, 1_000), now)
    # Advancing a whole frame per sample here so only the cost, never a
    # cooldown or the hold window, can be the reason the tier stays put.
    assert controller.tick(
        now, interactive=True, backlog_frames=0
    ) == Fraction(1, 2)


def test_a_window_inside_the_headroom_share_is_what_allows_a_step() -> None:
    """A request inside the budget but outside the share keeps the tier."""

    controller = _controller()  # 25 fps: 40 ms budget, 20 ms share
    assert controller.headroom_budget == Time(1, 50)
    now = _degraded_to_half(controller, Time.zero())
    window = controller.tuning.sample_window
    for index in range(window):
        # Every sample fits the budget; the first one exceeds the share.
        cost = Time(21, 1_000) if index == 0 else Time(1, 50)
        controller.observe_delivery(cost)
        now = now + Time(1, 1_000)
    assert controller.tick(
        now, interactive=True, backlog_frames=0
    ) == Fraction(1, 2)
    now = _feed(controller, Time(1, 50), now)
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1)


def test_the_monitor_cost_is_part_of_the_same_headroom_sample() -> None:
    """Request latency and monitor work are disjoint halves of a frame."""

    controller = _controller()  # 40 ms budget, 20 ms headroom share
    now = _degraded_to_half(controller, Time.zero())
    # 15 ms request + 10 ms monitor work = 25 ms: inside the budget, outside the
    # share, so it is not evidence for a larger raster.
    now = _feed(controller, Time(15, 1_000), now, display=Time(1, 100))
    assert controller.tick(
        now, interactive=True, backlog_frames=0
    ) == Fraction(1, 2)
    # 15 ms + 4 ms = 19 ms stays inside the share.
    now = _feed(controller, Time(15, 1_000), now, display=Time(1, 250))
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1)


def test_a_monitor_cost_without_a_delivered_frame_is_not_evidence() -> None:
    """A report the policy cannot attribute to a delivery changes nothing."""

    controller = _controller()
    now = _degraded_to_half(controller, Time.zero())
    assert controller.observe_display_cost(Time(1, 100)) is False
    now = now + Time(1, 2)
    assert controller.tick(
        now, interactive=True, backlog_frames=0
    ) == Fraction(1, 2)
    # One report was consumed by the delivery it belongs to and no later report
    # may rewrite that same sample.
    controller.observe_delivery(Time(1, 100))
    assert controller.observe_display_cost(Time(1, 100)) is True
    assert controller.observe_display_cost(Time(1, 2)) is False


def test_a_larger_monitor_ceiling_grants_no_upgrade_by_itself() -> None:
    """Geometry raises the ceiling only: the tier still needs new headroom."""

    controller = _controller()
    now = _degraded_to_half(controller, Time.zero())
    controller.set_base_scale(Fraction(1, 4), now)
    now = _all_over(controller, now)
    assert controller.tick(
        now, interactive=True, backlog_frames=0
    ) == Fraction(1, 4)
    now = now + controller.tuning.upgrade_hold

    # The window is maximised: the ceiling rises, the tier does not.
    controller.set_base_scale(Fraction(1), now)
    assert controller.base_scale == Fraction(1)
    now = now + controller.tuning.cooldown
    assert controller.tick(
        now, interactive=True, backlog_frames=0
    ) == Fraction(1, 4), "a new ceiling is not evidence of a capable machine"

    # Neither is a partial window gathered at the new geometry.
    window = controller.tuning.sample_window
    for _ in range(window - 1):
        controller.observe_delivery(Time(1, 100))
        now = now + Time(1, 1_000)
    now = now + controller.tuning.cooldown
    assert controller.tick(
        now, interactive=True, backlog_frames=0
    ) == Fraction(1, 4)
    controller.observe_delivery(Time(1, 100))
    now = now + controller.tuning.cooldown
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1, 2)


def test_an_upgrade_that_turns_out_too_expensive_steps_back_once() -> None:
    """One bounded round trip, not a per-frame flap.

    The machine that produces plenty of headroom at the half tier and then
    cannot afford the full tier may climb once and come back once.  Every step
    costs a full evidence window plus the cooldown and the hold window, so the
    picture cannot alternate per frame, and the policy never waits longer than
    those documented windows.
    """

    controller = _controller()
    tuning = controller.tuning
    controller.set_base_scale(Fraction(1), Time.zero())
    now = _all_over(controller, Time.zero())
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1, 2)
    now = now + tuning.upgrade_hold
    now = _all_clean(controller, now)
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1)

    # The full tier turns out to be too expensive: one step back, but not
    # before the documented cooldown has elapsed since the upgrade.
    now = now + tuning.cooldown
    now = _all_over(controller, now)
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1, 2)
    # ... and the hold window keeps it there instead of climbing again on the
    # next window.
    now = _all_clean(controller, now)
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1, 2)
    now = now + tuning.upgrade_hold
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1)


def test_a_new_budget_or_ceiling_drops_the_pending_delivery() -> None:
    """Half-paired evidence never survives the geometry it was measured at."""

    controller = _controller()
    controller.observe_delivery(Time(1, 100))
    controller.set_base_scale(Fraction(1, 2), Time.zero())
    assert controller.observe_display_cost(Time(1, 100)) is False
    controller.observe_delivery(Time(1, 100))
    controller.set_budget(Time(1, 60))
    assert controller.observe_display_cost(Time(1, 100)) is False


def test_never_upgrades_past_the_ceiling_of_a_small_monitor() -> None:
    controller = _controller()
    controller.set_base_scale(Fraction(1, 4), Time.zero())
    now = Time.zero()
    for _ in range(controller.tuning.sample_window):
        controller.observe_delivery(Time(1, 100))
        now = now + Time(1, 25)
    now = now + controller.tuning.upgrade_hold
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(
        1, 4
    )


def test_idle_returns_to_the_ceiling_immediately() -> None:
    controller = _controller()
    controller.set_base_scale(Fraction(1), Time.zero())
    now = _all_over(controller, Time.zero())
    assert controller.tick(now, interactive=True, backlog_frames=3) != Fraction(1)
    settled = controller.tick(now, interactive=False, backlog_frames=9)
    assert settled == Fraction(1)


def test_lowering_the_ceiling_lowers_the_current_tier_with_it() -> None:
    controller = _controller()
    controller.set_base_scale(Fraction(1), Time.zero())
    assert controller.scale == Fraction(1)
    controller.set_base_scale(Fraction(1, 4), Time(1, 25))
    assert controller.scale == Fraction(1, 4)
    assert controller.base_scale == Fraction(1, 4)


def test_a_new_frame_budget_drops_evidence_from_the_old_budget() -> None:
    controller = _controller()
    controller.set_base_scale(Fraction(1), Time.zero())
    now = _all_over(controller, Time.zero())
    controller.set_budget(Time(1, 60))
    assert controller.budget == Time(1, 60)
    assert controller.tick(now, interactive=True, backlog_frames=0) == Fraction(1)


def test_the_headroom_share_is_a_real_threshold_of_the_budget() -> None:
    """The share is not decoration: it is the gate the upgrade reads."""

    tuning = AutoPreviewQualityTuning()
    assert tuning.headroom == Fraction(1, 2)
    controller = _controller(budget=Time(1, 30))
    # 30 fps is 33.3 ms per frame; the next tier may be about twice as
    # expensive, so only a frame that stayed inside 16.7 ms is headroom.
    assert controller.headroom_budget == Time(1, 60)
    assert controller.headroom_budget < controller.budget
    controller.set_budget(Time(1, 60))
    assert controller.headroom_budget == Time(1, 120)


def _display_cost(**overrides: object) -> PreviewDisplayCost:
    fields: dict[str, object] = {
        "generation": 3,
        "clip_id": "clip-video",
        "presentation_time": Time(1, 5),
        "raster_scale": Fraction(1, 2),
        "canvas_pixels": (1_485, 836),
        "cost": Time(1, 500),
    }
    fields.update(overrides)
    return PreviewDisplayCost(**fields)  # type: ignore[arg-type]


def test_display_cost_values_are_validated() -> None:
    valid = _display_cost()
    assert valid.cost == Time(1, 500)
    assert valid.frame_key == (
        3,
        "clip-video",
        Time(1, 5),
        Fraction(1, 2),
    )
    for overrides in (
        {"generation": True},
        {"generation": -1},
        {"clip_id": ""},
        {"clip_id": 3},
        {"presentation_time": 0.5},
        {"raster_scale": Fraction(0)},
        {"canvas_pixels": (1,)},
        {"canvas_pixels": (1, -1)},
        {"cost": 0.5},
        {"cost": Time(-1, 1)},
    ):
        with pytest.raises((TypeError, ValueError)):
            _display_cost(**overrides)
    controller = _controller()
    with pytest.raises(ValueError):
        controller.observe_display_cost(Time(-1, 25))
    with pytest.raises(TypeError):
        controller.observe_display_cost(0)  # type: ignore[arg-type]


def test_a_display_cost_only_completes_the_delivery_of_the_same_frame() -> None:
    """Generation, tier and geometry cannot separate two consecutive frames."""

    controller = _controller()
    older = (1, "clip-video", Time.zero(), Fraction(1))
    newer = (1, "clip-video", Time(1, 25), Fraction(1))
    controller.observe_delivery(Time(1, 100), frame_key=newer)
    assert controller.observe_display_cost(
        Time(1, 5), frame_key=older
    ) is False
    # The rejected report left the open delivery exactly as it was.
    assert len(controller._samples) == 0
    assert controller.observe_display_cost(
        Time(1, 200), frame_key=newer
    ) is True
    assert len(controller._samples) == 1
    # A repeated report of the committed frame has no delivery to complete.
    assert controller.observe_display_cost(
        Time(1, 200), frame_key=newer
    ) is False
    assert len(controller._samples) == 1


def test_discarding_the_pending_delivery_keeps_the_completed_samples() -> None:
    """A generation discontinuity ends one delivery, not the whole window."""

    controller = _controller()
    controller.observe_delivery(Time(1, 100), frame_key=("kept",))
    assert controller.observe_display_cost(
        Time(1, 100), frame_key=("kept",)
    ) is True
    controller.observe_delivery(Time(1, 100), frame_key=("stale",))
    controller.discard_pending_delivery()
    # The discarded delivery can neither be completed by its report...
    assert controller.observe_display_cost(
        Time(1, 100), frame_key=("stale",)
    ) is False
    # ... nor committed by the next evaluation.
    controller.tick(Time.zero(), interactive=True, backlog_frames=0)
    assert len(controller._samples) == 1
    # A fresh delivery of the new generation still pairs normally.
    controller.observe_delivery(Time(1, 100), frame_key=("fresh",))
    assert controller.observe_display_cost(
        Time(1, 100), frame_key=("fresh",)
    ) is True
    assert len(controller._samples) == 2


def test_unkeyed_and_keyed_evidence_never_mix() -> None:
    """Backward-compatible unkeyed evidence stays separate from keyed frames."""

    controller = _controller()
    controller.observe_delivery(Time(1, 100))
    assert controller.observe_display_cost(Time(1, 40)) is True
    controller.observe_delivery(Time(1, 100), frame_key=("frame",))
    assert controller.observe_display_cost(Time(1, 40)) is False
    assert controller.observe_display_cost(
        Time(1, 40), frame_key=("frame",)
    ) is True
    assert len(controller._samples) == 2


def test_tuning_and_inputs_are_validated() -> None:
    with pytest.raises(ValueError):
        AutoPreviewQualityTuning(over_budget_samples=20, sample_window=10)
    with pytest.raises(ValueError):
        AutoPreviewQualityTuning(backlog_frames=0)
    with pytest.raises(TypeError):
        AutoPreviewQualityTuning(headroom=0.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        AutoPreviewQualityTuning(headroom=Fraction(1))
    with pytest.raises(ValueError):
        AutoPreviewQualityController(budget=Time.zero())
    controller = _controller()
    with pytest.raises(ValueError):
        controller.observe_delivery(Time(-1, 25))
    with pytest.raises(ValueError):
        controller.tick(Time.zero(), interactive=True, backlog_frames=-1)
    with pytest.raises(TypeError):
        controller.set_base_scale(Fraction(1), 0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        resolve_preview_raster_scale(PreviewQualityChoice.AUTO)
    assert resolve_preview_raster_scale(PreviewQualityChoice.HALF) == Fraction(1, 2)
    assert PREVIEW_RASTER_TIERS == (Fraction(1), Fraction(1, 2), Fraction(1, 4))
