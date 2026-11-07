"""Opt-in evidence for the preview resolution tiers and the automatic policy.

This harness measures the **production** Preview frame path for every preview
raster tier: the real Rust ``NativeVideoExecutor`` (decode, YUV->RGB color
conversion at the tier raster, RGB24 copy, shared compositor), the real Qt
bridge (``movix.ui.qt.real_media._build_qt_frame``) and the real monitor paint
step into a viewport-sized RGB raster. It reports per-frame stage times, the
delivered raster and bytes, the over-budget ratio at the Program edit-rate
budget, the sustained throughput, the seek/cancel behaviour and the process
memory peak.

It is a diagnostic, not a product path: nothing in ``src/`` imports it, no
threshold is encoded and it must not be added to default pytest. Results are
JSON so two runs on the same machine and material can be compared. Running it
offscreen is **not** physical present, DPI, RHI or audio evidence.

Example (Windows, repository root)::

    python tools/perf/preview_quality_baseline/main.py \
        --media "C:\\Users\\me\\Videos\\clip.mp4" --frames 90

The default report path is
``tests/.tmp/preview-quality-baseline/report.json``: disposable task data, not
a fixture and not Product evidence on its own.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from fractions import Fraction
import importlib.util
import json
from pathlib import Path
import statistics
import sys
import threading
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
PERF_TOOLS = REPO_ROOT / "tools" / "perf"
for extra in (REPO_ROOT / "src", PERF_TOOLS / "media_interaction_baseline"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

DEFAULT_MEDIA = Path(r"C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4")
DEFAULT_REPORT = REPO_ROOT / "tests" / ".tmp" / "preview-quality-baseline" / "report.json"
VIEWPORT = (1_280, 720)
TIERS = (
    ("full", Fraction(1)),
    ("half", Fraction(1, 2)),
    ("quarter", Fraction(1, 4)),
)


def _measurement_module() -> Any:
    path = (
        REPO_ROOT
        / "tools"
        / "perf"
        / "media_interaction_baseline"
        / "measure_media_interaction.py"
    )
    spec = importlib.util.spec_from_file_location("_movix_media_baseline", path)
    if spec is None or spec.loader is None:  # pragma: no cover - layout guard
        raise RuntimeError(f"cannot load the media interaction baseline: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _summary(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    ordered = sorted(values)
    return {
        "p50": round(statistics.median(ordered), 2),
        "p95": round(ordered[max(0, int(len(ordered) * 0.95) - 1)], 2),
        "p99": round(ordered[max(0, int(len(ordered) * 0.99) - 1)], 2),
        "max": round(ordered[-1], 2),
        "n": len(ordered),
    }


def _process_rss_mb() -> float | None:
    try:
        import psutil  # type: ignore[import-not-found]
    except Exception:
        return None
    return round(psutil.Process().memory_info().rss / (1024 * 1024), 1)


def _raster_bytes(width: int, height: int) -> int:
    return width * height * 3


def _canvas(width: int, height: int):
    from movix.core import ProgramCanvas

    return ProgramCanvas(width, height, Fraction(1, 1))


def _canvas_fit_scale(canvas, source_width: int, source_height: int) -> Fraction:
    """Exact uniform fit of the source display size inside the canvas."""

    width_ratio = Fraction(canvas.width_pixels, source_width)
    height_ratio = Fraction(canvas.height_pixels, source_height)
    return width_ratio if width_ratio <= height_ratio else height_ratio


def _full_scan_once(baseline: Any, media: Path) -> None:
    """Run one physical FULL_SCAN in the background (existing verification)."""

    from movix.media import CadenceProbeMode

    baseline.probe_local_media(media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)


def _source_raster(stream) -> tuple[int, int]:
    """Exact coded raster of the probed video stream."""

    width = stream.coded_width_pixels
    height = stream.coded_height_pixels
    if width is None or height is None:
        raise SystemExit("the probed video stream has no coded raster")
    return int(width), int(height)


def _measure_tier(
    baseline: Any,
    *,
    media: Path,
    probe,
    observation,
    canvas,
    canvas_label: str,
    tier_name: str,
    raster_scale: Fraction,
    frames: int,
    frame_rate: Fraction,
) -> dict[str, object]:
    """Run one tier's paced playback through the production frame path."""

    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter

    from movix.core import FrameRate, Time
    from movix.media._native import load_native_module
    from movix.ui.qt import real_media

    module = load_native_module()
    stream = baseline._video_stream(probe)
    source_width, source_height = _source_raster(stream)
    clip_scale = _canvas_fit_scale(canvas, source_width, source_height)

    budget_ms = 1000.0 / float(frame_rate)
    viewport_width, viewport_height = VIEWPORT
    stage_names = ("decode", "io", "color_conversion", "rgb24_copy", "compositor")
    totals: dict[str, list[float]] = {
        "total": [],
        "rust": [],
        "bridge": [],
        "paint": [],
    }
    intervals: list[float] = []
    raster_sizes: set[tuple[int, int]] = set()
    rss_peak = _process_rss_mb()
    composed = 0
    stage_totals = dict.fromkeys(stage_names, 0)
    # The one production executor the formal Preview drives.
    executor = module.NativeVideoExecutor(1, 1)
    deadline = None
    previous_end = None
    try:
        for index in range(frames):
            sample_time = Time.seconds(
                Fraction(1, 1) + Fraction(index, 1) / frame_rate
            )
            request = baseline._preview_request(
                media,
                probe=probe,
                observation=observation,
                canvas=canvas,
                sample_time=sample_time,
                generation=1,
                scale=clip_scale,
            )
            request = replace(request, raster_scale=raster_scale)
            demand = real_media.encode_native_video_demand(module, request)
            if deadline is None:
                deadline = time.perf_counter()
            wait = deadline - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
            deadline += 1.0 / float(frame_rate)
            started = time.perf_counter()
            delivery = executor.submit(demand, index + 1)
            if delivery is None:
                while True:
                    candidate = executor.run_next()
                    if candidate is None:
                        raise AssertionError("Preview executor closed early")
                    if candidate.kind == "frame" and candidate.serial == index + 1:
                        delivery = candidate
                        break
            arrived = time.perf_counter()
            frame = real_media._build_qt_frame(request, delivery)
            built = time.perf_counter()
            image = QImage(
                viewport_width,
                viewport_height,
                QImage.Format.Format_RGB888,
            )
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(
                QRectF(0, 0, viewport_width, viewport_height), frame.image
            )
            painter.end()
            consumed = time.perf_counter()
            totals["total"].append((consumed - started) * 1000.0)
            totals["rust"].append((arrived - started) * 1000.0)
            totals["bridge"].append((built - arrived) * 1000.0)
            totals["paint"].append((consumed - built) * 1000.0)
            if previous_end is not None:
                intervals.append((started - previous_end) * 1000.0)
            previous_end = consumed
            raster_sizes.add((frame.image.width(), frame.image.height()))
            composed = max(composed, int(executor.frames_composed))
            for name, read in (
                ("decode", executor.stage_decode_nanos),
                ("io", executor.stage_io_nanos),
                ("color_conversion", executor.stage_convert_nanos),
                ("rgb24_copy", executor.stage_pack_nanos),
                ("compositor", executor.stage_compose_nanos),
            ):
                stage_totals[name] = max(stage_totals[name], int(read))
            if index % 10 == 0:
                rss = _process_rss_mb()
                if rss is not None:
                    rss_peak = rss if rss_peak is None else max(rss_peak, rss)
    finally:
        executor.close()
    if not totals["total"]:
        return {"skipped": True, "reason": "no Preview frames were produced"}
    per_frame = max(1, composed)
    stage_ms = {
        name: round(value / 1_000_000.0 / per_frame, 3)
        for name, value in stage_totals.items()
    }
    total = _summary(totals["total"])
    assert total is not None
    size = sorted(raster_sizes)[-1] if raster_sizes else (0, 0)
    over_budget = sum(1 for value in totals["total"] if value > budget_ms)
    return {
        "canvas": canvas_label,
        "tier": tier_name,
        "raster_scale": str(raster_scale),
        "clip_scale": str(clip_scale),
        "source": f"{source_width}x{source_height}",
        "raster": f"{size[0]}x{size[1]}",
        "delivered_bytes": _raster_bytes(*size),
        "delivered_raster_sizes": sorted(
            f"{width}x{height}" for width, height in raster_sizes
        ),
        "frames": len(totals["total"]),
        "frames_composed": composed,
        "program_frame_budget_ms": round(budget_ms, 2),
        "per_frame_stage_ms": stage_ms,
        "wall_ms": {name: _summary(values) for name, values in totals.items()},
        "submit_interval_ms": _summary(intervals),
        "over_budget": over_budget,
        "over_budget_ratio": round(over_budget / len(totals["total"]), 4),
        "sustained_fps": (
            round(1000.0 / total["p50"], 1) if total["p50"] else None
        ),
        "rss_peak_mb": rss_peak,
        "scope": (
            "production NativeVideoExecutor + real Qt bridge + real monitor "
            "paint raster; offscreen, not physical present/DPI/RHI evidence"
        ),
    }


def _measure_seek_burst(
    baseline: Any,
    *,
    media: Path,
    probe,
    observation,
    canvas,
    canvas_label: str,
    tier_name: str,
    raster_scale: Fraction,
    frames: int,
    frame_rate: Fraction,
) -> dict[str, object]:
    """Measure generation-bumping seeks: latency, cancels and late rejects."""

    from movix.core import Time
    from movix.media._native import load_native_module
    from movix.ui.qt import real_media

    module = load_native_module()
    stream = baseline._video_stream(probe)
    source_width, source_height = _source_raster(stream)
    clip_scale = _canvas_fit_scale(canvas, source_width, source_height)
    latencies: list[float] = []
    cancelled = 0
    budget_ms = 1000.0 / float(frame_rate)
    native = load_native_module()
    executor = native.NativeVideoExecutor(1, 1)
    try:
        for index in range(frames):
            # A deterministic non-monotonic seek pattern: every demand is a new
            # generation, so the executor must cancel the in-flight frame.
            offset = Fraction((index * 37) % max(1, frames), 1) / frame_rate
            sample_time = Time.seconds(Fraction(1, 1) + offset)
            request = baseline._preview_request(
                media,
                probe=probe,
                observation=observation,
                canvas=canvas,
                sample_time=sample_time,
                generation=index + 1,
                scale=clip_scale,
            )
            request = replace(request, raster_scale=raster_scale)
            demand = real_media.encode_native_video_demand(module, request)
            started = time.perf_counter()
            delivery = executor.submit(demand, index + 1)
            if delivery is None:
                while True:
                    candidate = executor.run_next()
                    if candidate is None:
                        raise AssertionError("Preview executor closed early")
                    if (
                        candidate.kind == "frame"
                        and candidate.serial == index + 1
                    ):
                        delivery = candidate
                        break
                cancelled += 1
            frame = real_media._build_qt_frame(request, delivery)
            latencies.append((time.perf_counter() - started) * 1000.0)
            expected_width = max(
                1, int(Fraction(canvas.width_pixels) * raster_scale + Fraction(1, 2))
            )
            if frame.image.width() != expected_width:
                raise AssertionError(
                    "seek delivered a raster of another tier: "
                    f"{frame.image.width()} != {expected_width}"
                )
    finally:
        executor.close()
    summary = _summary(latencies)
    over = sum(1 for value in latencies if value > budget_ms)
    return {
        "canvas": canvas_label,
        "tier": tier_name,
        "raster_scale": str(raster_scale),
        "sample_count": len(latencies),
        "async_deliveries": cancelled,
        "latency_ms": summary,
        "over_budget": over,
        "over_budget_ratio": round(over / max(1, len(latencies)), 4),
    }


def _measure_pause_restore(
    baseline: Any,
    *,
    media: Path,
    probe,
    observation,
    canvas,
    canvas_label: str,
    frame_rate: Fraction,
) -> dict[str, object]:
    """Time the clear picture a paused monitor must be given back."""

    from movix.core import Time
    from movix.media._native import load_native_module
    from movix.ui.qt import real_media

    module = load_native_module()
    stream = baseline._video_stream(probe)
    source_width, source_height = _source_raster(stream)
    clip_scale = _canvas_fit_scale(canvas, source_width, source_height)
    native = load_native_module()
    executor = native.NativeVideoExecutor(1, 1)
    results: dict[str, object] = {"canvas": canvas_label}
    try:
        sample_time = Time.seconds(Fraction(3, 1))
        for name, scale in TIERS:
            request = replace(
                baseline._preview_request(
                    media,
                    probe=probe,
                    observation=observation,
                    canvas=canvas,
                    sample_time=sample_time,
                    generation=1,
                    scale=clip_scale,
                ),
                raster_scale=scale,
            )
            demand = real_media.encode_native_video_demand(module, request)
            started = time.perf_counter()
            delivery = executor.submit(demand, 1)
            if delivery is None:
                while True:
                    candidate = executor.run_next()
                    if candidate is None:
                        raise AssertionError("Preview executor closed early")
                    if candidate.kind == "frame":
                        delivery = candidate
                        break
            built = real_media._build_qt_frame(request, delivery)
            results[name] = {
                "total_ms": round((time.perf_counter() - started) * 1000.0, 2),
                "raster": f"{built.image.width()}x{built.image.height()}",
            }
    finally:
        executor.close()
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Preview raster tier and automatic policy baseline",
    )
    parser.add_argument("--media", type=Path, default=DEFAULT_MEDIA)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--frames", type=int, default=90)
    parser.add_argument("--seek-frames", type=int, default=30)
    parser.add_argument("--frame-rate", type=int, default=30)
    parser.add_argument(
        "--canvases",
        default="1920x1080,3840x2088",
        help="comma separated WxH Program canvases",
    )
    parser.add_argument(
        "--concurrent-full-scan",
        action="store_true",
        help=(
            "also run one physical FULL_SCAN of the same media in a background "
            "thread while each tier plays, i.e. the existing background "
            "verification load"
        ),
    )
    parser.add_argument("--timeout", type=float, default=900.0)
    arguments = parser.parse_args(argv)

    baseline = _measurement_module()
    media = arguments.media
    if not media.exists():
        raise SystemExit(f"media file does not exist: {media}")
    frame_rate = Fraction(arguments.frame_rate, 1)
    probe = baseline._quick_index(media, 1)["probe"]
    observation = baseline._observe_quick(media)
    report: dict[str, object] = {
        "media": str(media),
        "media_bytes": media.stat().st_size,
        "frame_rate": str(frame_rate),
        "viewport": f"{VIEWPORT[0]}x{VIEWPORT[1]}",
        "frames": arguments.frames,
        "seek_frames": arguments.seek_frames,
        "rss_start_mb": _process_rss_mb(),
        "playback": [],
        "seek": [],
        "pause_restore": [],
        "coverage": {
            "measured": [
                "decode",
                "io",
                "color_conversion",
                "rgb24_copy",
                "compositor",
                "qt_bridge",
                "monitor_paint_raster",
            ],
            "not_measured": [
                "physical present / swap interval",
                "DPI and native window",
                "RHI/GPU backend",
                "physical audio",
            ],
        },
    }
    started = time.perf_counter()
    scan_threads: list[Any] = []
    for spec in arguments.canvases.split(","):
        width_text, height_text = spec.lower().split("x")
        canvas = _canvas(int(width_text), int(height_text))
        canvas_label = f"{width_text}x{height_text}"
        for name, scale in TIERS:
            if time.perf_counter() - started > arguments.timeout:
                raise SystemExit("baseline timed out")
            if arguments.concurrent_full_scan:
                scan = threading.Thread(
                    target=_full_scan_once,
                    args=(baseline, media),
                    daemon=True,
                )
                scan.start()
                scan_threads.append(scan)
            row = _measure_tier(
                baseline,
                media=media,
                probe=probe,
                observation=observation,
                canvas=canvas,
                canvas_label=canvas_label,
                tier_name=name,
                raster_scale=scale,
                frames=arguments.frames,
                frame_rate=frame_rate,
            )
            row["concurrent_full_scan"] = bool(arguments.concurrent_full_scan)
            report["playback"].append(row)
            for scan in scan_threads:
                scan.join(timeout=arguments.timeout)
            scan_threads.clear()
            report["seek"].append(
                _measure_seek_burst(
                    baseline,
                    media=media,
                    probe=probe,
                    observation=observation,
                    canvas=canvas,
                    canvas_label=canvas_label,
                    tier_name=name,
                    raster_scale=scale,
                    frames=arguments.seek_frames,
                    frame_rate=frame_rate,
                )
            )
        report["pause_restore"].append(
            _measure_pause_restore(
                baseline,
                media=media,
                probe=probe,
                observation=observation,
                canvas=canvas,
                canvas_label=canvas_label,
                frame_rate=frame_rate,
            )
        )
    report["rss_end_mb"] = _process_rss_mb()
    report["wall_seconds"] = round(time.perf_counter() - started, 1)
    arguments.report.parent.mkdir(parents=True, exist_ok=True)
    arguments.report.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\nreport written to {arguments.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
