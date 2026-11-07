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
    PreviewQualityChoice,
    auto_base_raster_scale,
    canvas_display_raster_size,
    preview_display_raster_size,
    resolve_preview_raster_scale,
)
from movix.core import ProgramCanvas, Time


def _controller(**overrides: object) -> AutoPreviewQualityController:
    tuning = AutoPreviewQualityTuning(**overrides)
    return AutoPreviewQualityController(
        budget=Time(1, 25),
        tuning=tuning,
    )


def _all_over(controller: AutoPreviewQualityController, now: Time) -> Time:
    """Feed a full window of over-budget samples and return the window end.

    Only 1 ms of scheduler time passes per sample, so a fed window never also
    satisfies a cooldown by accident.
    """

    window = controller.tuning.sample_window
    for _ in range(window):
        controller.observe_delivery(Time(1, 10))
        now = now + Time(1, 1_000)
    return now


def _all_clean(controller: AutoPreviewQualityController, now: Time) -> Time:
    window = controller.tuning.sample_window
    for _ in range(window):
        controller.observe_delivery(Time(1, 100))
        now = now + Time(1, 1_000)
    return now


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
