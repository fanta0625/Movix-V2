"""Regression for the Preview memory ledger's playback continuity evidence.

These tests exercise the tool's pure evidence boundary with real sample
sequences.  They do not open a window and do not touch production code: the
point is that a paused, prematurely ended, stalled or frame-starved window can
never be reported as a continuous-playback plateau.
"""

from __future__ import annotations

import importlib.util
from fractions import Fraction
from pathlib import Path
import sys

import pytest

_TOOL_ROOT = (
    Path(__file__).resolve().parents[2]
    / "tools"
    / "perf"
    / "preview_memory_ledger"
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


playback = _load_module(
    "movix_preview_memory_ledger_playback", _TOOL_ROOT / "playback.py"
)

PlaybackSample = playback.PlaybackSample
PlaybackThresholds = playback.PlaybackThresholds
evaluate = playback.evaluate_playback_window
abort_reason = playback.abort_reason
plan = playback.plan_playback


def _sample(
    *,
    elapsed: float,
    position: float,
    frame: float | None,
    playing: bool = True,
    status: str = "playing",
    visual: str = "frame",
    error: str | None = None,
) -> PlaybackSample:
    return PlaybackSample(
        elapsed_seconds=elapsed,
        position_seconds=Fraction(position).limit_denominator(1_000_000),
        frame_seconds=(
            None
            if frame is None
            else Fraction(frame).limit_denominator(1_000_000)
        ),
        requested_playing=playing,
        playback_status=status,
        visual_status=visual,
        error=error,
    )


def _healthy_window(
    *,
    seconds: float = 10.0,
    step: float = 0.01,
    fps: float = 30.0,
    start: float = 0.0,
) -> list[PlaybackSample]:
    samples: list[PlaybackSample] = []
    count = int(round(seconds / step))
    for index in range(count + 1):
        elapsed = index * step
        position = start + elapsed
        samples.append(
            _sample(
                elapsed=elapsed,
                position=position,
                frame=round(position * fps) / fps,
            )
        )
    return samples


def _reason(reasons: tuple[str, ...], prefix: str) -> bool:
    return any(
        reason == prefix or reason.startswith(prefix + ":")
        for reason in reasons
    )


def _thresholds(
    *,
    target: float = 10.0,
    clip: float = 60.0,
) -> PlaybackThresholds:
    return PlaybackThresholds(
        target_seconds=target,
        clip_duration_seconds=clip,
        expected_frames_per_second=30.0,
        min_progress_ratio=0.5,
        stall_seconds=5.0,
    )


def test_advancing_playback_with_new_frames_is_a_valid_window() -> None:
    evidence = evaluate(_healthy_window(), _thresholds())
    assert evidence.valid, evidence.reasons
    assert evidence.reasons == ()
    assert evidence.advanced_seconds == pytest.approx(10.0, abs=0.02)
    assert evidence.progress_ratio == pytest.approx(1.0, abs=0.01)
    assert evidence.frames_delivered > 250
    assert evidence.eos_seen is False
    assert evidence.error_seen is False
    assert evidence.paused_seconds == pytest.approx(0.0, abs=0.02)


def test_window_that_never_plays_is_invalid() -> None:
    samples = [
        _sample(
            elapsed=index * 0.1,
            position=0.032,
            frame=0.032,
            playing=False,
            status="paused",
        )
        for index in range(101)
    ]
    evidence = evaluate(samples, _thresholds())
    assert not evidence.valid
    assert "not_playing_at_window_start" in evidence.reasons
    assert "unexpected_pause" in evidence.reasons
    assert _reason(evidence.reasons, "insufficient_progress")
    assert evidence.paused_seconds > 9.0


def test_unexpected_pause_inside_a_window_is_invalid() -> None:
    healthy = _healthy_window(seconds=10.0)
    samples: list[PlaybackSample] = []
    for index, sample in enumerate(healthy):
        if index * 0.01 >= 4.0:
            samples.append(
                _sample(
                    elapsed=sample.elapsed_seconds,
                    position=float(sample.position_seconds),
                    frame=float(sample.frame_seconds or 0.0),
                    playing=False,
                    status="paused",
                )
            )
        else:
            samples.append(sample)
    evidence = evaluate(samples, _thresholds())
    assert not evidence.valid
    assert "unexpected_pause" in evidence.reasons
    assert evidence.paused_seconds == pytest.approx(6.0, abs=0.05)


def test_premature_eos_is_invalid_and_aborts_early() -> None:
    samples = _healthy_window(seconds=3.0)
    samples.append(
        _sample(
            elapsed=3.01,
            position=3.01,
            frame=3.0,
            status="ended",
            visual="outside",
        )
    )
    evidence = evaluate(samples, _thresholds())
    assert not evidence.valid
    assert "unexpected_eos" in evidence.reasons
    assert evidence.eos_seen is True
    assert abort_reason(samples, _thresholds()) == "unexpected_eos"


def test_no_progress_with_a_still_frame_is_invalid() -> None:
    samples = [
        _sample(elapsed=index * 0.1, position=1.0, frame=1.0)
        for index in range(101)
    ]
    evidence = evaluate(samples, _thresholds())
    assert not evidence.valid
    assert _reason(evidence.reasons, "insufficient_progress")
    assert "no_frame_delivery" in evidence.reasons
    assert "playback_stalled:10.0s" in evidence.reasons
    assert evidence.max_stall_seconds == pytest.approx(10.0, abs=0.02)
    assert abort_reason(samples, _thresholds()) == "playback_stalled:10.0s"


def test_advancing_position_without_new_frames_is_invalid() -> None:
    samples = [
        _sample(elapsed=index * 0.01, position=index * 0.01, frame=0.0)
        for index in range(1001)
    ]
    evidence = evaluate(samples, _thresholds())
    assert not evidence.valid
    assert "no_frame_delivery" in evidence.reasons


def test_playback_error_is_invalid_and_aborts_early() -> None:
    samples = _healthy_window(seconds=2.0)
    samples.append(
        _sample(
            elapsed=2.01,
            position=2.01,
            frame=2.0,
            status="error",
            visual="error",
            error="media/decode_failed",
        )
    )
    evidence = evaluate(samples, _thresholds())
    assert not evidence.valid
    assert "playback_error:media/decode_failed" in evidence.reasons
    assert evidence.error_seen is True
    assert abort_reason(samples, _thresholds()) == (
        "playback_error:media/decode_failed"
    )


def test_window_that_runs_past_the_clip_is_invalid() -> None:
    samples = _healthy_window(seconds=10.0, start=52.0)
    evidence = evaluate(samples, _thresholds(target=10.0, clip=60.0))
    assert not evidence.valid
    assert "reached_clip_end" in evidence.reasons
    assert "window_exceeds_clip" in evidence.reasons


def test_plan_rejects_a_window_longer_than_the_clip() -> None:
    with pytest.raises(playback.PlaybackPlanError):
        plan(window_seconds=120.0, clip_duration_seconds=60.0, total_windows=3)


def test_plan_reports_explicit_replays_instead_of_continuous_playback() -> None:
    repeated = plan(
        window_seconds=28.0,
        clip_duration_seconds=60.0,
        total_windows=6,
    )
    assert repeated.windows_per_pass == 2
    assert repeated.passes == 3
    assert repeated.replay_count == 2
    assert repeated.continuous is False
    assert repeated.as_dict()["expected_replays_at_realtime"] == 2
    assert [repeated.windows_in_pass(index) for index in range(3)] == [2, 2, 2]

    continuous = plan(
        window_seconds=28.0,
        clip_duration_seconds=60.0,
        total_windows=2,
    )
    assert continuous.replay_count == 0
    assert continuous.continuous is True
    assert continuous.as_dict()["expected_replays_at_realtime"] == 0


def test_pass_continues_until_the_clip_end_is_actually_near() -> None:
    # A 20 s window plus the 2 s margin still fits when 30 s of Clip remain,
    # even if the previous window advanced less than realtime.
    assert not playback.needs_replay(
        position_seconds=30.0,
        clip_duration_seconds=60.0,
        window_seconds=20.0,
    )
    # At 39.19 s only 20.81 s remain: one more window would reach the Clip end.
    assert playback.needs_replay(
        position_seconds=39.19,
        clip_duration_seconds=60.0,
        window_seconds=20.0,
    )
    assert playback.needs_replay(
        position_seconds=59.5,
        clip_duration_seconds=60.0,
        window_seconds=1.0,
        pass_margin_seconds=2.0,
    )
    with pytest.raises(ValueError):
        playback.needs_replay(
            position_seconds=1.0,
            clip_duration_seconds=0.0,
            window_seconds=1.0,
        )


def test_plan_keeps_the_last_pass_short() -> None:
    plan_three = plan(
        window_seconds=20.0,
        clip_duration_seconds=60.0,
        total_windows=5,
    )
    assert plan_three.windows_per_pass == 2
    assert plan_three.passes == 3
    assert plan_three.windows_in_pass(2) == 1
    with pytest.raises(IndexError):
        plan_three.windows_in_pass(3)
