"""Focused tests for the opt-in PresentMon cadence analysis tool."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


_TOOL_ROOT = (
    Path(__file__).resolve().parents[2] / "tools" / "perf" / "presentmon_cadence"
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
    "movix_presentmon_cadence_analyze",
    _TOOL_ROOT / "analyze.py",
)

_HEADER = (
    "Application,ProcessID,SwapChainAddress,PresentRuntime,PresentMode,"
    "VidPnSourceId,LayerIndex,TimeInMs,MsBetweenPresents,"
    "MsBetweenDisplayChange\n"
)


def _write(path: Path, rows: list[str]) -> Path:
    path.write_text(_HEADER + "".join(rows), encoding="utf-8")
    return path


def _row(
    time_ms: str,
    presents: str,
    display: str = "NA",
    *,
    pid: str = "42",
    address: str = "0xAB",
) -> str:
    return (
        f"pythonw3.13.exe,{pid},{address},DXGI,Composed: Flip,0,0,"
        f"{time_ms},{presents},{display}\n"
    )


def test_long_gap_is_retained_in_interval_stats(tmp_path: Path) -> None:
    """A real stall must survive in max/p95; only a gap split is heuristic."""

    csv_path = _write(
        tmp_path / "present.csv",
        [
            _row("100", "NA", "NA"),
            _row("110", "10", "11"),
            _row("130", "20", "21"),
            # A 4850 ms stall: retained now, previously dropped as a segment
            # boundary row.
            _row("4980", "4850", "4850"),
            _row("5000", "20", "20"),
        ],
    )

    report = _ANALYZE.analyze_path(csv_path, gap_threshold_ms=1500.0)
    surface = report["surfaces"][0]

    assert surface["boundary_excluded"] == 1
    presents = surface["ms_between_presents"]
    assert presents["count"] == 4
    assert presents["max_ms"] == 4850
    assert presents["gt80ms"] == 1

    # The heuristic split is informational and does not feed the distribution.
    assert [segment["count"] for segment in surface["gap_segments"]] == [3, 2]
    assert surface["gap_segments"][1]["start_ms"] == 4980
    assert surface["primary_gap_segment"]["count"] == 3


def test_mixed_surfaces_are_grouped_not_merged(tmp_path: Path) -> None:
    """Different PIDs/swapchains must be reported separately."""

    csv_path = _write(
        tmp_path / "present.csv",
        [
            _row("0", "NA", "NA", pid="1", address="0xA"),
            _row("10", "10", "10", pid="1", address="0xA"),
            _row("20", "10", "10", pid="1", address="0xA"),
            _row("1000", "NA", "NA", pid="2", address="0xB"),
            _row("1100", "100", "100", pid="2", address="0xB"),
        ],
    )

    report = _ANALYZE.analyze_path(csv_path, gap_threshold_ms=1500.0)

    assert report["rows"] == 5
    assert report["surface_count"] == 2
    assert report["mixed_input"] is True

    first, second = report["surfaces"]
    assert first["process_id"] == "1"
    assert first["swap_chain_address"] == "0xA"
    assert first["ms_between_presents"]["count"] == 2
    assert second["process_id"] == "2"
    assert second["swap_chain_address"] == "0xB"
    # Each surface drops only its own first row, never the other surface's.
    assert second["boundary_excluded"] == 1
    assert second["ms_between_presents"]["count"] == 1


def test_single_surface_is_not_marked_mixed(tmp_path: Path) -> None:
    csv_path = _write(
        tmp_path / "present.csv",
        [
            _row("0", "NA", "NA"),
            _row("16", "16", "16"),
        ],
    )

    report = _ANALYZE.analyze_path(csv_path)

    assert report["surface_count"] == 1
    assert report["mixed_input"] is False


def test_na_and_non_finite_values_are_skipped_and_counted(
    tmp_path: Path,
) -> None:
    csv_path = _write(
        tmp_path / "present.csv",
        [
            _row("0", "NA", "NA"),
            _row("10", "10", "nan"),
            _row("20", "inf", "10"),
            _row("40", "20", "20"),
        ],
    )

    surface = _ANALYZE.analyze_path(csv_path)["surfaces"][0]

    assert surface["na_presents"] == 2  # first row NA + inf
    assert surface["na_display"] == 2  # first row NA + NaN
    assert surface["ms_between_presents"]["count"] == 2
    assert surface["ms_between_presents"]["max_ms"] == 20
    # inf/NaN are never coerced to 0.
    assert surface["ms_between_presents"]["min_ms"] == 10


def test_window_filter_uses_supplied_interval(tmp_path: Path) -> None:
    csv_path = _write(
        tmp_path / "present.csv",
        [
            _row("0", "NA", "NA"),
            _row("10", "10", "10"),
            _row("20", "10", "10"),
            _row("5000", "4980", "4980"),
            _row("5010", "10", "10"),
        ],
    )

    full = _ANALYZE.analyze_path(csv_path)
    assert full["surfaces"][0]["ms_between_presents"]["max_ms"] == 4980

    report = _ANALYZE.analyze_path(csv_path, window_ms=(0.0, 1000.0))
    surface = report["surfaces"][0]

    assert report["window_ms"] == [0.0, 1000.0]
    assert surface["rows"] == 3
    # The out-of-window stall at 5000 is excluded by the explicit selection,
    # not by a gap heuristic.
    assert surface["ms_between_presents"]["max_ms"] == 10


def test_percentile_nearest_rank() -> None:
    assert _ANALYZE.percentile([10.0], 50) == 10.0
    assert _ANALYZE.percentile([10.0, 20.0], 50) == 10.0
    assert _ANALYZE.percentile([10.0, 20.0, 30.0, 40.0], 50) == 20.0
    assert _ANALYZE.percentile([1.0, 2.0, 3.0, 4.0], 95) == 4.0
