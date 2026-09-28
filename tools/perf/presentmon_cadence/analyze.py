"""Analyze PresentMon 2.6.0 CSV captures into a documented cadence summary.

This is opt-in diagnostic tooling under ``tools/perf/``. Nothing in ``src/``
imports it and it is not part of the product path. It reads a PresentMon
``present.csv`` and reports, per presenting surface:

* swapchain / runtime / present-mode identity (the inputs used to attribute
  which surface was captured),
* ``MsBetweenPresents`` and ``MsBetweenDisplayChange`` distributions,
* an optional heuristic gap segmentation for reading the capture.

Method notes (kept explicit because the numbers are cited as evidence):

* ``MsBetweenPresents`` is the interval between the *start* of consecutive
  ``Present()`` calls on one swapchain (application present cadence).
* ``MsBetweenDisplayChange`` is PresentMon's ETW-based estimate of the interval
  between when consecutive frames were displayed. It is not an external
  optical scanout measurement.
* Rows are grouped by presenting surface (``ProcessID`` + ``SwapChainAddress``)
  and interval statistics are computed per surface. The only row ever excluded
  from a surface's interval statistics is that surface's first row, which has
  no in-surface predecessor. Long intervals, including a real stall across a
  pause/seek, are never dropped from the distribution.
* ``NA`` and non-finite values are skipped and counted, never coerced to 0.
* Quantiles use the nearest-rank method on the ascending sample: ``pNN`` is the
  value at 1-based rank ``ceil(nn/100 * n)``.
* ``gt80ms`` is a descriptive count only; it is not a pass/fail threshold.
* ``gap_segments`` (``--gap-threshold-ms``, default 1500 ms) is a heuristic
  view of how one surface's capture is spread over time. It never removes rows
  from the interval statistics and is **not** evidence of playback continuity
  or of "continuous playback"; continuity must come from the recorded operation
  log. ``--window-ms START END`` selects an explicit interval that the operator
  must derive from that operation log.
* Mixed ``ProcessID``/``SwapChainAddress`` input is grouped by surface. Pass
  ``--require-single-surface`` to reject a multi-surface capture instead.

Attribution caveat (narrowed): in the recorded configuration the captured
events are consistent with the Timeline ``QQuickView`` swapchain and none could
be attributed to Preview, so these data cannot evaluate Preview cadence.
PresentMon records DXGI swapchain presents; the Qt Widgets Preview repaints
through the raster backing store and the Qt Windows platform plugin flushes it
with GDI ``BitBlt`` rather than a DXGI ``Present()``. Whether some other Windows
presentation event can cover that raster path is not verified here.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path
from typing import Iterable, Sequence

IDENTITY_COLUMNS = (
    "SwapChainAddress",
    "PresentRuntime",
    "PresentMode",
    "ProcessID",
    "VidPnSourceId",
    "LayerIndex",
)

SURFACE_COLUMNS = ("ProcessID", "SwapChainAddress")


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [row for row in csv.DictReader(handle) if row]


def as_float(value: object) -> float | None:
    try:
        parsed = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if math.isnan(parsed) or math.isinf(parsed):
        return None
    return parsed


def percentile(ordered: list[float], rank: int) -> float:
    index = max(
        0,
        min(len(ordered) - 1, math.ceil(rank / 100 * len(ordered)) - 1),
    )
    return ordered[index]


def interval_stats(values: Iterable[float]) -> dict:
    ordered = sorted(values)
    if not ordered:
        return {"count": 0}
    return {
        "count": len(ordered),
        "mean_ms": round(sum(ordered) / len(ordered), 3),
        "min_ms": round(ordered[0], 3),
        "p50_ms": round(percentile(ordered, 50), 3),
        "p90_ms": round(percentile(ordered, 90), 3),
        "p95_ms": round(percentile(ordered, 95), 3),
        "p99_ms": round(percentile(ordered, 99), 3),
        "max_ms": round(ordered[-1], 3),
        "gt80ms": sum(1 for value in ordered if value > 80.0),
    }


def gap_segments(
    rows: list[dict[str, str]],
    times: list[float | None],
    gap_threshold_ms: float,
) -> list[dict]:
    """Heuristically split one surface's rows by ``TimeInMs`` gaps.

    This is a reading aid only. It does not feed the interval distributions and
    does not establish that a segment is continuous playback.
    """

    segments: list[dict] = []
    start: int | None = None
    previous_index: int | None = None
    previous_time: float | None = None
    for index, value in enumerate(times):
        if value is None:
            continue
        if start is None:
            start = index
        elif previous_time is not None and value - previous_time > gap_threshold_ms:
            assert previous_index is not None
            segments.append(_segment(rows, times, start, previous_index))
            start = index
        previous_index = index
        previous_time = value
    if start is not None:
        assert previous_index is not None
        segments.append(_segment(rows, times, start, previous_index))
    return segments


def _segment(
    rows: list[dict[str, str]],
    times: list[float | None],
    start: int,
    end: int,
) -> dict:
    start_ms = times[start] or 0.0
    end_ms = times[end] or start_ms
    return {
        "start_ms": round(start_ms, 1),
        "end_ms": round(end_ms, 1),
        "duration_ms": round(end_ms - start_ms, 1),
        "count": end - start + 1,
    }


def _surface_report(
    rows: list[dict[str, str]],
    gap_threshold_ms: float,
) -> dict:
    identity = {
        column: dict(Counter(row.get(column, "") for row in rows))
        for column in IDENTITY_COLUMNS
    }
    presents = [as_float(row.get("MsBetweenPresents", "")) for row in rows]
    display = [as_float(row.get("MsBetweenDisplayChange", "")) for row in rows]
    times = [as_float(row.get("TimeInMs", "")) for row in rows]

    # Only the first row of the surface has no in-surface predecessor. Every
    # other interval value, however long, stays in the distribution.
    excluded = {0} if rows else set()
    present_values = [
        value
        for index, value in enumerate(presents)
        if value is not None and index not in excluded
    ]
    display_values = [
        value
        for index, value in enumerate(display)
        if value is not None and index not in excluded
    ]
    valid_times = [value for value in times if value is not None]
    segments = gap_segments(rows, times, gap_threshold_ms)
    return {
        "process_id": rows[0].get("ProcessID", "") if rows else None,
        "swap_chain_address": (
            rows[0].get("SwapChainAddress", "") if rows else None
        ),
        "rows": len(rows),
        "first_time_ms": round(valid_times[0], 1) if valid_times else None,
        "last_time_ms": round(valid_times[-1], 1) if valid_times else None,
        "identity": identity,
        "na_presents": sum(1 for value in presents if value is None),
        "na_display": sum(1 for value in display if value is None),
        "boundary_excluded": len(excluded),
        "gap_threshold_ms": gap_threshold_ms,
        "gap_segments": segments,
        "primary_gap_segment": max(
            segments, key=lambda segment: segment["count"], default=None
        ),
        "ms_between_presents": interval_stats(present_values),
        "ms_between_display_change": interval_stats(display_values),
    }


def analyze_path(
    path: Path,
    gap_threshold_ms: float = 1500.0,
    window_ms: Sequence[float] | None = None,
) -> dict:
    rows = read_rows(path)
    if window_ms is not None:
        low, high = float(window_ms[0]), float(window_ms[1])
        rows = [
            row
            for row in rows
            if (time := as_float(row.get("TimeInMs", ""))) is not None
            and low <= time <= high
        ]

    grouped: dict[tuple[str, str], list[dict[str, str]]] = {}
    order: list[tuple[str, str]] = []
    for row in rows:
        key = tuple(row.get(column, "") for column in SURFACE_COLUMNS)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(row)

    surfaces = [
        _surface_report(grouped[key], gap_threshold_ms) for key in order
    ]
    times = [as_float(row.get("TimeInMs", "")) for row in rows]
    valid_times = [value for value in times if value is not None]
    span_ms = (
        round(valid_times[-1] - valid_times[0], 1)
        if len(valid_times) >= 2
        else None
    )
    return {
        "path": str(path),
        "rows": len(rows),
        "time_span_ms": span_ms,
        "window_ms": (
            [float(window_ms[0]), float(window_ms[1])]
            if window_ms is not None
            else None
        ),
        "surface_count": len(surfaces),
        "mixed_input": len(surfaces) > 1,
        "surfaces": surfaces,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="+", type=Path)
    parser.add_argument("--gap-threshold-ms", type=float, default=1500.0)
    parser.add_argument(
        "--window-ms",
        type=float,
        nargs=2,
        metavar=("START", "END"),
        default=None,
        help=(
            "Analyze only rows with START <= TimeInMs <= END. The operator "
            "must derive this interval from the recorded operation log; the "
            "tool cannot verify continuity by itself."
        ),
    )
    parser.add_argument(
        "--require-single-surface",
        action="store_true",
        help="Reject a capture that contains more than one presenting surface.",
    )
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    reports = []
    for path in args.csv:
        report = analyze_path(path, args.gap_threshold_ms, args.window_ms)
        if args.require_single_surface and report["mixed_input"]:
            parser.error(
                f"{path}: capture contains {report['surface_count']} presenting "
                "surfaces; single-surface evidence required"
            )
        reports.append(report)
    text = json.dumps(reports, indent=2)
    print(text)
    if args.json_out is not None:
        args.json_out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
