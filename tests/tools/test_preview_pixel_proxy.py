"""Focused tests for the opt-in Preview pixel-proxy analysis tool."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_TOOL_ROOT = (
    Path(__file__).resolve().parents[2] / "tools" / "perf" / "preview_pixel_proxy"
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_ANALYZE = _load_module(
    "movix_preview_pixel_proxy_analyze",
    _TOOL_ROOT / "analyze.py",
)


def _series(*pairs):
    return [list(pair) for pair in pairs]


def test_parse_rect_accepts_string_and_sequence() -> None:
    assert _ANALYZE.parse_rect("1,2,3,4") == (1, 2, 3, 4)
    assert _ANALYZE.parse_rect([1, 2, 3, 4]) == (1, 2, 3, 4)


@pytest.mark.parametrize(
    "value",
    ["1,2,3", "1,2,3,4,5", "4,4,4,4", "0,20,10,5"],
)
def test_parse_rect_rejects_invalid(value: str) -> None:
    with pytest.raises((TypeError, ValueError)):
        _ANALYZE.parse_rect(value)


def test_identical_series_has_no_change() -> None:
    series = _series((0.0, "a"), (10.0, "a"), (20.0, "a"))
    assert _ANALYZE.change_indices(series) == []
    assert _ANALYZE.change_intervals_ms(series) == []


def test_change_indices_ignore_baseline_and_none() -> None:
    # baseline "a" is not a change; None is skipped; b/c are changes.
    series = _series(
        (0.0, "a"),
        (10.0, "a"),
        (20.0, None),
        (30.0, "b"),
        (40.0, "b"),
        (50.0, "c"),
    )
    assert _ANALYZE.change_indices(series) == [3, 5]
    assert _ANALYZE.change_intervals_ms(series) == [20.0]


def test_interval_stats_nearest_rank() -> None:
    stats = _ANALYZE.interval_stats([1.0, 2.0, 3.0, 4.0, 5.0])
    assert stats["count"] == 5
    assert stats["p50_ms"] == 3.0
    assert stats["p95_ms"] == 5.0
    assert stats["max_ms"] == 5.0


def test_interval_stats_skips_non_finite_and_empty() -> None:
    assert _ANALYZE.interval_stats([]) == {"count": 0}
    stats = _ANALYZE.interval_stats([None, float("inf"), 2.0])
    assert stats["count"] == 1
    assert stats["p50_ms"] == 2.0


def test_period_stats_static_vs_playing() -> None:
    static = _ANALYZE.period_stats(
        _series((0.0, "a"), (1000.0, "a"), (2000.0, "a")),
        seconds=2.0,
    )
    assert static["distinct_signatures"] == 1
    assert static["change_events"] == 0
    assert static["change_hz"] == 0.0
    assert static["interval"] == {"count": 0}
    assert static["sample_interval"]["p50_ms"] == 1000.0

    playing = _ANALYZE.period_stats(
        _series((0.0, "a"), (40.0, "b"), (80.0, "c"), (120.0, "d")),
        seconds=0.12,
    )
    assert playing["change_events"] == 3
    assert playing["change_hz"] == pytest.approx(25.0, abs=0.5)
    assert playing["interval"]["count"] == 2
    assert playing["interval"]["p50_ms"] == 40.0


def test_period_stats_counts_sampling_failures() -> None:
    stats = _ANALYZE.period_stats(
        _series((0.0, "a"), (10.0, None), (20.0, "b")), seconds=0.02
    )
    assert stats["samples"] == 3
    assert stats["valid_samples"] == 2
    assert stats["sample_failures"] == 1


def test_normalize_capture_legacy_format() -> None:
    raw = {
        "main_hwnd": "0x100",
        "preview_rect": [0, 0, 100, 50],
        "control_rect": [0, 60, 100, 90],
        "paused": {"seconds": 3.0, "series": {"preview": [[0.0, "a"]]}},
        "playing": {"series": {"preview": [[0.0, "a"], [40.0, "b"]]}},
    }
    capture = _ANALYZE.normalize_capture(raw)
    assert [phase["name"] for phase in capture["phases"]] == ["paused", "playing"]
    assert set(capture["regions"]) == {"preview", "control"}
    assert capture["regions"]["preview"]["screen_rect"] == [0, 0, 100, 50]


def test_build_report_fields_semantics_and_dpi() -> None:
    raw = {
        "tool": _ANALYZE.TOOL_NAME,
        "code_state": "deadbeef",
        "sampling_start_utc": "2026-09-29T00:00:00.000+00:00",
        "sampling_end_utc": "2026-09-29T00:00:30.000+00:00",
        "windows": {"dpi": 192, "dpr": 2.0, "window_rect": [0, 0, 200, 100]},
        "regions": {"preview": {"screen_rect": [10, 10, 110, 60]}},
        "phases": [
            {
                "name": "playing",
                "seconds": 1.0,
                "series": {"preview": [[0.0, "a"], [40.0, "b"]]},
            }
        ],
    }
    report = _ANALYZE.build_report(raw)
    assert report["code_state"] == "deadbeef"
    assert report["sampling_start_utc"] == raw["sampling_start_utc"]
    assert report["dpi_condition"] == {
        "dpi": 192,
        "dpr": 2.0,
        "display_scaling": "200%",
    }
    assert report["regions"]["preview"]["screen_rect"] == [10, 10, 110, 60]
    assert report["phases"]["playing"]["preview"]["change_events"] == 1
    assert report["semantics"]["change_count"] == "not a video frame count"
    assert any("present interval" in item for item in report["semantics"]["not"])
    assert report["measurement_boundaries"]
    assert report["known_perturbations"]
    assert report["errors"] == []


def test_build_report_flags_invalid_region() -> None:
    raw = {
        "regions": {"preview": {"screen_rect": [10, 10, 10, 60]}},
        "phases": [
            {"name": "playing", "series": {"preview": [[0.0, "a"]]}}
        ],
    }
    report = _ANALYZE.build_report(raw)
    assert "invalid region rect: preview" in report["errors"]


def test_build_report_preserves_capture_errors() -> None:
    raw = {
        "errors": ["target window is not visible or is minimized"],
        "regions": {"preview": {"screen_rect": [0, 0, 10, 10]}},
        "phases": [{"name": "paused", "series": {"preview": []}}],
    }
    report = _ANALYZE.build_report(raw)
    assert report["errors"] == ["target window is not visible or is minimized"]
