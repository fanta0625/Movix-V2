"""Real playback feedback: bounded evidence, no timer, no self-feeding.

The observer judges continuous playback and seeks differently, ignores the
single slow frame, drops the cold sample after a discontinuity, latches a
triggered source against task storms and never reads a wall clock.
"""

from __future__ import annotations

from movix.app import (
    ProxyFeedbackTuning,
    ProxyPlaybackFeedbackObserver,
    ProxyPlaybackSample,
    ProxySampleKind,
)
from movix.core import Time
from movix.media import ProxyTriggerReason

BUDGET = Time(1, 30)
REVISION = "rev-a"


def _tick(index: int) -> Time:
    return Time(index, 30)


def _sample(
    *,
    index: int,
    latency: Time,
    playing: bool = True,
    asset_id: str = "asset-1",
    revision: str = REVISION,
    observed_at: Time | None = None,
) -> ProxyPlaybackSample:
    return ProxyPlaybackSample(
        asset_id=asset_id,
        media_revision=revision,
        observed_at=_tick(index) if observed_at is None else observed_at,
        demand_time=_tick(index),
        latency=latency,
        budget=BUDGET,
        playing=playing,
    )


def test_sustained_playback_over_budget_triggers_exactly_once() -> None:
    observer = ProxyPlaybackFeedbackObserver()
    trigger = None
    triggers = 0
    for index in range(20):
        result = observer.note_sample(
            _sample(index=index, latency=Time(2, 30))
        )
        if result is not None:
            trigger = result
            triggers += 1
    assert triggers == 1
    assert trigger is not None
    assert trigger.reason is ProxyTriggerReason.SUSTAINED_OVER_BUDGET
    assert trigger.budget == BUDGET
    assert trigger.median_latency > BUDGET
    assert observer.is_latched("asset-1") is True


def test_one_slow_frame_never_triggers() -> None:
    observer = ProxyPlaybackFeedbackObserver()
    results = [
        observer.note_sample(
            _sample(
                index=index,
                latency=Time(3, 30) if index == 6 else Time(1, 100),
            )
        )
        for index in range(20)
    ]
    assert results == [None] * 20
    assert observer.is_latched("asset-1") is False


def test_a_single_temporary_load_spike_is_not_sustained() -> None:
    observer = ProxyPlaybackFeedbackObserver()
    # Three over-budget frames inside an otherwise healthy window.
    latencies = [
        Time(2, 30) if index in (4, 5, 6) else Time(1, 100)
        for index in range(20)
    ]
    results = [
        observer.note_sample(_sample(index=index, latency=latency))
        for index, latency in enumerate(latencies)
    ]
    assert all(result is None for result in results)


def test_seeking_is_judged_separately_from_continuous_playback() -> None:
    observer = ProxyPlaybackFeedbackObserver()
    # Slow seeks are a seek verdict, never a playback verdict.
    trigger = None
    for index in range(8):
        result = observer.note_sample(
            _sample(
                index=index * 30,
                latency=Time(1, 5),
                playing=False,
            )
        )
        trigger = result or trigger
    assert trigger is not None
    assert trigger.reason is ProxyTriggerReason.SLOW_SEEK


def test_a_seek_is_not_classified_as_a_slow_sequential_frame() -> None:
    observer = ProxyPlaybackFeedbackObserver()
    continuous = _sample(index=2, latency=Time(1, 30))
    jump = _sample(index=30, latency=Time(1, 30))
    assert observer.classify(continuous) is ProxySampleKind.SEEK  # first sample
    observer.note_sample(continuous)
    assert observer.classify(_sample(index=3, latency=Time(1, 30))) is (
        ProxySampleKind.SEQUENTIAL
    )
    assert observer.classify(jump) is ProxySampleKind.SEEK
    # A paused delivery is always a seek/scrub sample.
    assert observer.classify(
        _sample(index=4, latency=Time(1, 30), playing=False)
    ) is ProxySampleKind.SEEK


def test_the_first_sample_after_a_discontinuity_is_dropped_as_cold() -> None:
    tuning = ProxyFeedbackTuning(
        sequential_window=2,
        sequential_min_samples=1,
        sequential_over_budget_samples=1,
    )
    observer = ProxyPlaybackFeedbackObserver(tuning)
    first = observer.note_sample(_sample(index=0, latency=Time(9, 30)))
    assert first is None
    # Only the cold sample was dropped, not the whole window.
    second = observer.note_sample(_sample(index=1, latency=Time(9, 30)))
    assert second is None
    third = observer.note_sample(_sample(index=2, latency=Time(9, 30)))
    assert third is not None


def test_a_changed_revision_resets_the_evidence_and_the_latch() -> None:
    observer = ProxyPlaybackFeedbackObserver()
    for index in range(20):
        observer.note_sample(_sample(index=index, latency=Time(2, 30)))
    assert observer.is_latched("asset-1") is True
    new_revision = [
        observer.note_sample(
            _sample(index=index, latency=Time(1, 100), revision="rev-b")
        )
        for index in range(20)
    ]
    assert all(result is None for result in new_revision)


def test_a_cooldown_survives_an_explicit_reset() -> None:
    observer = ProxyPlaybackFeedbackObserver()
    for index in range(20):
        observer.note_sample(_sample(index=index, latency=Time(2, 30)))
    observer.reset_source("asset-1")
    # Immediately after the reset the cooldown still applies on the same clock.
    result = observer.note_sample(
        _sample(index=21, latency=Time(2, 30), observed_at=Time(20, 30))
    )
    assert result is None
    assert observer.diagnostics()["triggers"] == 1
    # After the cooldown the evidence can decide again.
    later = [
        observer.note_sample(
            _sample(index=index, latency=Time(2, 30), observed_at=Time(index, 1))
        )
        for index in range(40, 60)
    ]
    assert any(item is not None for item in later)


def test_evidence_state_is_bounded() -> None:
    tuning = ProxyFeedbackTuning(max_sources=3)
    observer = ProxyPlaybackFeedbackObserver(tuning)
    for index in range(10):
        observer.note_sample(
            _sample(index=index, latency=Time(1, 100), asset_id=f"a{index}")
        )
    assert observer.diagnostics()["sources"] == 3
