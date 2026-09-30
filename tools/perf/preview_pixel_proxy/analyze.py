"""Statistics for the Preview region pixel-sampling proxy (platform-independent).

This module is the pure, testable half of
`tools/perf/preview_pixel_proxy/`. It turns a raw capture (metadata plus, per
phase, a list of ``[t_ms, signature_or_null]`` samples per region) into the
report that states the measured quantity, the sampling facts and the explicit
measurement boundaries. It never touches Win32; the Windows sampler lives in
``sample.py`` and is imported only when sampling.

Measurement meaning (do not over-read the numbers):

* It measures the **region-level visible update cadence** of a fixed screen
  rectangle: the rate at which the post-composition visible pixels of that
  rectangle change between adjacent samples.
* Two adjacent samples with an identical signature mean the sampled pixels did
  not change; they do **not** mean that no frame was submitted or presented.
* The change count is **not** a video frame count.
* It is **not** a DXGI/DWM present interval, an application-internal frame
  counter, or an external optical scanout.

Nothing in ``src/`` imports this module. It is opt-in diagnostic tooling.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

TOOL_NAME = "preview_pixel_proxy"
TOOL_VERSION = "1.0.0"

SEMANTICS = {
    "measures": (
        "region-level visible update cadence of a fixed screen rectangle "
        "(post-DWM-composition visible pixels)"
    ),
    "unit": "adjacent-sample visible pixel changes per second",
    "adjacent_identical_signature": (
        "the sampled pixels did not change since the previous sample; it does "
        "NOT mean that no frame was submitted or presented"
    ),
    "change_count": "not a video frame count",
    "not": [
        "DXGI/DWM present interval",
        "DWM surface-specific present interval",
        "application-internal frame counter",
        "external optical scanout",
        "display refresh rate or end-to-end latency",
        "per-video-frame delivery guarantee",
    ],
    "naming": (
        "must not be called Preview present interval, Preview FPS, DWM "
        "cadence, optical scanout, or a strict frame-delivery guarantee"
    ),
}

MEASUREMENT_BOUNDARIES = [
    "Temporal resolution is the achieved sample interval; changes faster "
    "than the sample period are aliased or missed.",
    "A frame redrawn with identical pixels is not counted, so render cadence "
    "with repeated frames is not observable.",
    "The rectangle is fixed in screen coordinates: window move, resize, DPI "
    "change, layout change or occlusion invalidates it.",
    "GDI screen readback captures post-composition pixels; it cannot separate "
    "the app's GDI submission from DWM composition.",
    "The raw sample is a visible-pixel signature, not an identity of the "
    "submitted frame or of the media frame.",
]

KNOWN_PERTURBATIONS = [
    "GDI screen readback consumes ordinary CPU and can perturb the system "
    "under observation; the achieved sample rate is reported per phase.",
    "The sampling process itself may contend with the observed app on CPU.",
    "Screen rects are in virtualized or physical coordinates according to the "
    "sampler process's DPI-awareness; the recorded DPI condition defines "
    "which.",
]

_LEGACY_PHASES = ("paused", "playing")


def parse_rect(value) -> tuple[int, int, int, int]:
    """Parse ``left,top,right,bottom`` or a 4-item sequence into ints."""

    if isinstance(value, str):
        parts = value.split(",")
    else:
        parts = list(value)
    if len(parts) != 4:
        raise ValueError("rect needs left,top,right,bottom")
    rect = tuple(int(part) for part in parts)
    if rect[2] <= rect[0] or rect[3] <= rect[1]:
        raise ValueError("rect must have right>left and bottom>top")
    return rect


def interval_stats(values) -> dict:
    """Nearest-rank count/mean/min/p50/p95/p99/max over finite samples."""

    samples = sorted(
        value for value in values if value is not None and math.isfinite(value)
    )
    count = len(samples)
    if count == 0:
        return {"count": 0}

    def rank(percent: float) -> float:
        index = max(1, math.ceil(percent / 100.0 * count))
        return samples[index - 1]

    return {
        "count": count,
        "mean_ms": round(sum(samples) / count, 4),
        "min_ms": round(samples[0], 4),
        "p50_ms": round(rank(50), 4),
        "p95_ms": round(rank(95), 4),
        "p99_ms": round(rank(99), 4),
        "max_ms": round(samples[-1], 4),
    }


def _normalize_series(points) -> list[list]:
    series: list[list] = []
    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("series entries must be [t_ms, signature]")
        signature = point[1]
        series.append(
            [float(point[0]), None if signature is None else str(signature)]
        )
    return series


def change_indices(series) -> list[int]:
    """Indices whose signature differs from the previous valid sample.

    The first valid sample establishes the baseline and is never a change, so
    an all-identical series yields zero changes. ``None`` samples are treated
    as sampling failures and never compared.
    """

    changes: list[int] = []
    previous: str | None = None
    for index, (_, signature) in enumerate(series):
        if signature is None:
            continue
        if previous is not None and signature != previous:
            changes.append(index)
        previous = signature
    return changes


def change_intervals_ms(series) -> list[float]:
    """Milliseconds between consecutive change events in one series."""

    changes = change_indices(series)
    return [
        series[changes[index]][0] - series[changes[index - 1]][0]
        for index in range(1, len(changes))
    ]


def period_stats(
    series,
    *,
    seconds: float | None = None,
    samples: int | None = None,
    effective_hz: float | None = None,
) -> dict:
    """Per-region statistics for one sampling phase."""

    valid = [point for point in series if point[1] is not None]
    first = series[0][0] if series else 0.0
    last = series[-1][0] if series else 0.0
    span_ms = round(last - first, 4)
    span_s = span_ms / 1000.0
    change_events = len(change_indices(series))
    sample_intervals = [
        series[index][0] - series[index - 1][0]
        for index in range(1, len(series))
    ]
    if effective_hz is None:
        denominator = seconds if seconds else span_s
        effective_hz = (
            round((len(series) if samples is None else samples) / denominator, 4)
            if denominator
            else 0.0
        )
    return {
        "samples": len(series) if samples is None else samples,
        "valid_samples": len(valid),
        "sample_failures": len(series) - len(valid),
        "span_ms": span_ms,
        "effective_hz": effective_hz,
        "distinct_signatures": len({point[1] for point in valid}),
        "change_events": change_events,
        "change_hz": (
            round(change_events / span_s, 4) if span_s > 0 else 0.0
        ),
        "sample_interval": interval_stats(sample_intervals),
        "interval": interval_stats(change_intervals_ms(series)),
    }


def normalize_capture(raw: dict) -> dict:
    """Return a canonical capture with a ``phases`` list.

    Accepts both the current sampler format (already ``phases``) and the
    2026-09-29 feasibility-trial format (``paused``/``playing``).
    """

    capture = dict(raw)
    phases: list[dict] = []
    if raw.get("phases"):
        for phase in raw["phases"]:
            phases.append(
                {
                    "name": phase.get("name", "phase"),
                    "seconds": phase.get("seconds"),
                    "samples": phase.get("samples"),
                    "effective_hz": phase.get("effective_hz"),
                    "series": {
                        region: _normalize_series(series)
                        for region, series in (phase.get("series") or {}).items()
                    },
                }
            )
    else:
        for name in _LEGACY_PHASES:
            phase = raw.get(name)
            if not isinstance(phase, dict):
                continue
            phases.append(
                {
                    "name": name,
                    "seconds": phase.get("seconds"),
                    "samples": phase.get("samples"),
                    "effective_hz": phase.get("effective_hz"),
                    "series": {
                        region: _normalize_series(series)
                        for region, series in (phase.get("series") or {}).items()
                    },
                }
            )
    capture["phases"] = phases
    if not capture.get("regions"):
        regions: dict = {}
        if raw.get("preview_rect"):
            regions["preview"] = {
                "screen_rect": list(raw["preview_rect"]),
                "region_source": "preview_rect (legacy capture)",
            }
        if raw.get("control_rect"):
            regions["control"] = {
                "screen_rect": list(raw["control_rect"]),
                "region_source": "control_rect (legacy capture)",
            }
        capture["regions"] = regions
    return capture


def _dpi_condition(windows: dict) -> dict:
    dpi = windows.get("dpi")
    dpr = windows.get("dpr")
    scaling = None
    if isinstance(dpi, (int, float)) and dpi:
        scaling = f"{round(dpi / 96.0 * 100)}%"
    return {"dpi": dpi, "dpr": dpr, "display_scaling": scaling}


def build_report(raw: dict) -> dict:
    """Build the full measurement report from a raw capture dict."""

    capture = normalize_capture(raw)
    windows = raw.get("windows") or {}
    errors = list(raw.get("errors") or [])
    for name, region in (capture.get("regions") or {}).items():
        try:
            parse_rect(region.get("screen_rect"))
        except (TypeError, ValueError):
            errors.append(f"invalid region rect: {name}")
    report = {
        "tool": TOOL_NAME,
        "tool_version": raw.get("tool_version", TOOL_VERSION),
        "code_state": raw.get("code_state"),
        "sampling_start_utc": raw.get("sampling_start_utc"),
        "sampling_end_utc": raw.get("sampling_end_utc"),
        "windows": windows,
        "dpi_condition": _dpi_condition(windows),
        "regions": capture.get("regions") or {},
        "target_hz": raw.get("target_hz"),
        "semantics": SEMANTICS,
        "measurement_boundaries": MEASUREMENT_BOUNDARIES,
        "known_perturbations": KNOWN_PERTURBATIONS,
        "errors": errors,
        "phases": {},
    }
    for phase in capture["phases"]:
        report["phases"][phase["name"]] = {
            region: period_stats(
                series,
                seconds=phase.get("seconds"),
                samples=phase.get("samples"),
                effective_hz=phase.get("effective_hz"),
            )
            for region, series in phase["series"].items()
        }
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Re-analyze a raw Preview pixel-proxy capture into a report."
        )
    )
    parser.add_argument("capture", type=Path)
    parser.add_argument("--code-state", default=None)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args(argv)

    raw = json.loads(args.capture.read_text(encoding="utf-8"))
    if args.code_state:
        raw["code_state"] = args.code_state
    report = build_report(raw)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
