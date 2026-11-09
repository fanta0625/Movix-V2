"""Deterministic tests for the opt-in Preview A/V cadence metrics.

The probe's ``no_frame_delivery_gaps`` is the only place that decides "how long
did the monitor go without a new accepted frame", so its window edges, its empty
and single-frame cases, and its window clipping are verified here without Qt,
media or a real window.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_TOOL_ROOT = (
    Path(__file__).resolve().parents[2]
    / "tools"
    / "perf"
    / "preview_av_cadence"
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_METRICS = _load_module(
    "movix_preview_av_cadence_metrics",
    _TOOL_ROOT / "cadence_metrics.py",
)
no_frame_delivery_gaps = _METRICS.no_frame_delivery_gaps


def test_gaps_cover_the_window_start_the_frames_and_the_window_end() -> None:
    gaps = no_frame_delivery_gaps(0.0, 2.0, (0.5, 0.7))

    assert gaps["frame_count"] == 2
    assert gaps["first_frame_gap_ms"] == pytest.approx(500.0)
    assert gaps["internal_gap_max_ms"] == pytest.approx(200.0)
    assert gaps["last_frame_gap_ms"] == pytest.approx(1300.0)
    assert gaps["longest_gap_without_new_frame_ms"] == pytest.approx(1300.0)


def test_a_window_without_frames_reports_the_whole_window() -> None:
    gaps = no_frame_delivery_gaps(10.0, 11.5, ())

    assert gaps["frame_count"] == 0
    assert gaps["first_frame_gap_ms"] == pytest.approx(1500.0)
    assert gaps["internal_gap_max_ms"] is None
    assert gaps["last_frame_gap_ms"] == pytest.approx(1500.0)
    assert gaps["longest_gap_without_new_frame_ms"] == pytest.approx(1500.0)


def test_a_single_frame_reports_both_window_edges() -> None:
    gaps = no_frame_delivery_gaps(0.0, 1.0, (0.4,))

    assert gaps["frame_count"] == 1
    assert gaps["first_frame_gap_ms"] == pytest.approx(400.0)
    assert gaps["internal_gap_max_ms"] is None
    assert gaps["last_frame_gap_ms"] == pytest.approx(600.0)
    assert gaps["longest_gap_without_new_frame_ms"] == pytest.approx(600.0)


@pytest.mark.parametrize(
    ("window_end", "frames", "expected"),
    (
        # A frame that only arrived during the stop/drain path is not part of
        # the measured window.
        (1.0, (0.5, 1.4), (500.0, None, 500.0, 1)),
        # Unordered input is sorted before the gaps are measured.
        (1.0, (0.8, 0.2), (200.0, 600.0, 200.0, 2)),
        # A frame exactly on a window edge still counts.
        (1.0, (0.0, 1.0), (0.0, 1000.0, 0.0, 2)),
        # A repeated timestamp is a zero internal gap, not a missing frame.
        (1.0, (0.5, 0.5), (500.0, 0.0, 500.0, 2)),
    ),
)
def test_gaps_only_use_frames_inside_the_window(
    window_end: float,
    frames: tuple[float, ...],
    expected: tuple[float, float | None, float, int],
) -> None:
    first, internal, last, count = expected
    gaps = no_frame_delivery_gaps(0.0, window_end, frames)

    assert gaps["frame_count"] == count
    assert gaps["first_frame_gap_ms"] == pytest.approx(first)
    assert gaps["internal_gap_max_ms"] == (
        None if internal is None else pytest.approx(internal)
    )
    assert gaps["last_frame_gap_ms"] == pytest.approx(last)


def test_the_reported_longest_gap_is_the_largest_reported_interval() -> None:
    gaps = no_frame_delivery_gaps(5.0, 9.0, (5.2, 5.3, 8.9))

    candidates = [
        gaps["first_frame_gap_ms"],
        gaps["internal_gap_max_ms"],
        gaps["last_frame_gap_ms"],
    ]
    assert gaps["longest_gap_without_new_frame_ms"] == max(candidates)


def test_a_window_that_ends_before_it_starts_is_rejected() -> None:
    with pytest.raises(ValueError):
        no_frame_delivery_gaps(1.0, 0.5, (0.75,))
