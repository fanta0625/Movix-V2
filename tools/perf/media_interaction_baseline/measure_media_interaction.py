"""Opt-in baseline for import / card / filmstrip / preview-gate timing.

This harness measures the real production owners (``movix.media``) without Qt:
the quick index, the physical full verification, retained observation reuse,
the Media Panel representative thumbnail, the Timeline filmstrip visible set,
interactive (P0) sample latency, warm decoder reuse, and the cancellation
counters a viewport change produces.

It is a diagnostic, not a product path: nothing in ``src/`` imports it, no
threshold is encoded, and it must not be added to default pytest. Results are
written as JSON so two runs on the same machine/material can be compared.

Example (Windows, repository root)::

    python tools/perf/media_interaction_baseline/measure_media_interaction.py

The default report path is
``tests/.tmp/media-interaction-baseline/report.json``: disposable task data,
not a fixture and not Product evidence on its own.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
import json
from pathlib import Path
import importlib.util
import statistics
import sys
import threading
import time
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from movix.core import (  # noqa: E402
    ContainerStreamBinding,
    StreamKind,
    Time,
    VideoDisplayTransform,
)
from movix.media import (  # noqa: E402
    CadenceProbeMode,
    MediaLocationObservation,
    MediaObservationBatchRequest,
    MediaObservationOwner,
    MediaObservationRequest,
    MediaObservationScope,
    MediaUriKind,
    RepresentativeThumbnailOwner,
    RepresentativeThumbnailRequest,
    TimelineFilmstripOwner,
    TimelineFilmstripSampleIdentity,
    TimelineFilmstripSamplePriority,
    TimelineFilmstripSampleRequest,
    local_media_target,
    observe_media_target,
    probe_local_media,
)


DEFAULT_REPORT = (
    REPO_ROOT
    / "tests"
    / ".tmp"
    / "media-interaction-baseline"
    / "report.json"
)
DEFAULT_MEDIA = Path(r"C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4")


def _scope(name: str = "baseline") -> MediaObservationScope:
    return MediaObservationScope(
        tab_id=f"tab-{name}",
        session_id=f"session-{name}",
        runtime_id=f"runtime-{name}",
        runtime_generation=1,
        project_id="project-baseline",
        project_revision=0,
        source_context_id="source-context-baseline",
        source_context_revision=0,
    )


def _timed(action: Callable[[], object]) -> tuple[object, float]:
    start = time.perf_counter()
    value = action()
    return value, (time.perf_counter() - start) * 1_000.0


def _stats(samples: list[float]) -> dict[str, float]:
    return {
        "median_ms": round(statistics.median(samples), 2),
        "slowest_ms": round(max(samples), 2),
        "fastest_ms": round(min(samples), 2),
        "runs": len(samples),
    }


def _video_stream(probe):
    return next(
        stream
        for stream in probe.streams
        if stream.kind is StreamKind.VIDEO
    )


def _physical_stream(observation, container_stream_index: int):
    return next(
        value
        for value in observation.revision_signature.physical_streams
        if value.container_stream_index == container_stream_index
    )


def _binding(observation, container_stream_index: int) -> ContainerStreamBinding:
    signature = _physical_stream(observation, container_stream_index)
    return ContainerStreamBinding(
        container_stream_index,
        StreamKind.VIDEO,
        signature.format_stream_id,
    )


def _quick_index(path: Path, repeats: int) -> dict[str, object]:
    samples: list[float] = []
    probe = None
    for _ in range(repeats):
        probe, elapsed = _timed(
            lambda: probe_local_media(
                path,
                cadence_probe_mode=CadenceProbeMode.NONE,
            )
        )
        samples.append(elapsed)
    assert probe is not None
    return {"timing": _stats(samples), "probe": probe}


def _full_scan(path: Path) -> dict[str, object]:
    probe, elapsed = _timed(
        lambda: probe_local_media(
            path,
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
        )
    )
    return {"timing": {"single_run_ms": round(elapsed, 2)}, "probe": probe}


def _observe_quick(path: Path):
    target = local_media_target(str(path))
    return observe_media_target(
        "asset-baseline",
        target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        cadence_probe_mode=CadenceProbeMode.NONE,
    )


def _observation_request(path: Path, scope: MediaObservationScope):
    target = local_media_target(str(path))
    return MediaObservationRequest(
        asset_id="asset-baseline",
        target=target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        scope=scope,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )


def _await_batch(owner: MediaObservationOwner, request, *, timeout: float):
    start = time.perf_counter()
    results = []
    owner.subscribe_batch(
        MediaObservationBatchRequest((request,)),
        results.append,
    )
    deadline = time.monotonic() + timeout
    while not results:
        assert time.monotonic() < deadline, "observation did not deliver"
        time.sleep(0.01)
    assert results[0].lifecycle.value == "ready", results[0]
    return (time.perf_counter() - start) * 1_000.0


def _observation_reuse(
    path: Path,
    *,
    scope: MediaObservationScope,
    timeout: float,
) -> dict[str, object]:
    owner = MediaObservationOwner(max_workers=2)
    request = _observation_request(path, scope)
    try:
        cold_ms = _await_batch(owner, request, timeout=timeout)
        warm = [
            _await_batch(owner, request, timeout=timeout)
            for _ in range(3)
        ]
        return {
            "cold_full_scan_ms": round(cold_ms, 2),
            "retained_hit": _stats(warm),
            "physical_scan_count": owner.physical_scan_count,
            "retained_hits": owner.retained_observation_hits,
            "retained_misses": owner.retained_observation_misses,
            "retained_bypasses": owner.retained_observation_bypasses,
        }
    finally:
        owner.close()
        owner._executor.shutdown(wait=True)


def _thumbnail(
    path: Path,
    probe,
    observation,
    scope: MediaObservationScope,
    *,
    width: int = 128,
    height: int = 72,
    timeout: float = 120.0,
) -> dict[str, object]:
    owner = RepresentativeThumbnailOwner()
    stream = _video_stream(probe)
    signature = _physical_stream(observation, stream.container_stream_index)
    request = RepresentativeThumbnailRequest(
        scope=scope,
        asset_id="asset-baseline",
        stream_id="video-stream-0",
        target=local_media_target(str(path)),
        binding=_binding(observation, stream.container_stream_index),
        media_revision=1,
        revision_signature=observation.revision_signature,
        source_time=signature.presentation_offset,
        presentation_offset=signature.presentation_offset,
        display_transform=VideoDisplayTransform(),
        display_width_pixels=width,
        display_height_pixels=height,
        implementation_revision=1,
    )
    try:
        samples: list[float] = []
        for _ in range(3):
            start = time.perf_counter()
            deliveries = []
            owner.subscribe(request, deliveries.append)
            deadline = time.monotonic() + timeout
            while not deliveries:
                assert time.monotonic() < deadline, "thumbnail did not deliver"
                time.sleep(0.005)
            assert deliveries[0].lifecycle.value == "ready", deliveries[0]
            samples.append((time.perf_counter() - start) * 1_000.0)
        return {
            "card_first_frame": _stats(samples),
            "size_pixels": [width, height],
        }
    finally:
        owner.close()
        owner._executor.shutdown(wait=True)


def _filmstrip_identity(
    path: Path,
    probe,
    observation,
    *,
    source_time: Time,
    width: int = 96,
    height: int = 54,
    asset_id: str = "asset-baseline",
) -> TimelineFilmstripSampleIdentity:
    stream = _video_stream(probe)
    signature = _physical_stream(observation, stream.container_stream_index)
    return TimelineFilmstripSampleIdentity(
        asset_id=asset_id,
        stream_id="video-stream-0",
        target=local_media_target(str(path)),
        binding=_binding(observation, stream.container_stream_index),
        media_revision=1,
        revision_signature=observation.revision_signature,
        source_presentation_time=source_time,
        presentation_offset=signature.presentation_offset,
        display_transform=VideoDisplayTransform(),
        display_width_pixels=width,
        display_height_pixels=height,
        implementation_revision=1,
    )


def _request_for(
    identity: TimelineFilmstripSampleIdentity,
    scope: MediaObservationScope,
    *,
    priority: TimelineFilmstripSamplePriority = (
        TimelineFilmstripSamplePriority.VISIBLE
    ),
) -> TimelineFilmstripSampleRequest:
    return TimelineFilmstripSampleRequest(
        scope=scope,
        generation=1,
        identity=identity,
        priority=priority,
    )


def _complete_set(
    owner: TimelineFilmstripOwner,
    requests,
    *,
    timeout: float,
) -> float:
    start = time.perf_counter()
    deliveries = []
    owner.subscribe_batch(tuple(requests), deliveries.append)
    deadline = time.monotonic() + timeout
    while len(deliveries) < len(requests):
        assert time.monotonic() < deadline, "filmstrip did not deliver"
        time.sleep(0.005)
    assert all(
        delivery.lifecycle.value == "ready" for delivery in deliveries
    ), deliveries
    return (time.perf_counter() - start) * 1_000.0


def _filmstrip(
    path: Path,
    probe,
    observation,
    scope: MediaObservationScope,
    *,
    samples: int,
    visible_seconds: float,
    scroll_seconds: float,
    timeout: float,
) -> dict[str, object]:
    owner = TimelineFilmstripOwner(max_workers=1)
    stream = _video_stream(probe)
    offset = _physical_stream(
        observation, stream.container_stream_index
    ).presentation_offset
    step = Fraction(visible_seconds) / max(samples, 1)
    identities = tuple(
        _filmstrip_identity(
            path,
            probe,
            observation,
            source_time=offset + Time.seconds(step * index),
        )
        for index in range(samples)
    )
    p0 = identities[0]
    rest = identities[1:]
    scrolled = tuple(
        _filmstrip_identity(
            path,
            probe,
            observation,
            source_time=offset
            + Time.seconds(Fraction(scroll_seconds) + step * index),
        )
        for index in range(min(4, samples))
    )
    try:
        p0_cold = _complete_set(
            owner,
            (
                _request_for(
                    p0,
                    scope,
                    priority=TimelineFilmstripSamplePriority.INTERACTIVE,
                ),
            ),
            timeout=timeout,
        )
        p0_warm = _complete_set(
            owner,
            (_request_for(p0, scope),),
            timeout=timeout,
        )
        opens_after_p0 = owner.decoder_open_count
        visible_cold = _complete_set(
            owner,
            tuple(_request_for(identity, scope) for identity in rest),
            timeout=timeout,
        )
        visible_warm = _complete_set(
            owner,
            tuple(_request_for(identity, scope) for identity in rest),
            timeout=timeout,
        )
        opens_after_visible = owner.decoder_open_count
        # A scroll/zoom gesture revokes the plan it replaces: the cancelled
        # samples must be refused rather than decoded.
        stale_requests = tuple(
            _request_for(identity, scope) for identity in scrolled
        )
        stale = owner.subscribe_batch(stale_requests, lambda delivery: None)
        for subscription in stale:
            owner.mark_stale(subscription)
        scroll_ms = _complete_set(
            owner,
            stale_requests,
            timeout=timeout,
        )
        return {
            "p0_single_cold_ms": round(p0_cold, 2),
            "p0_single_warm_ms": round(p0_warm, 2),
            "visible_set_cold_ms": round(visible_cold, 2),
            "visible_set_warm_ms": round(visible_warm, 2),
            "scroll_cancel_and_complete_ms": round(scroll_ms, 2),
            "decoder_opens_after_p0": opens_after_p0,
            "decoder_opens_after_visible": opens_after_visible,
            "cancelled_subscriptions": owner.cancelled_subscription_count,
            "samples": samples,
            "visible_seconds": visible_seconds,
            "scroll_seconds": scroll_seconds,
        }
    finally:
        owner.close()
        owner._executor.shutdown(wait=True)


def _progressive_filmstrip(
    path: Path, probe, observation, scope: MediaObservationScope,
    *, samples: int, visible_seconds: float, timeout: float,
) -> dict[str, object]:
    """Measure fresh-owner cell centres, distinguishing fill from accuracy."""
    offset = _physical_stream(
        observation, _video_stream(probe).container_stream_index
    ).presentation_offset
    step = Fraction(visible_seconds) / max(samples, 1)
    requests = tuple(
        TimelineFilmstripSampleRequest(
            scope=scope, generation=1, progressive=True,
            identity=_filmstrip_identity(
                path, probe, observation,
                source_time=(
                    offset + Time.seconds(step * Fraction(2 * i + 1, 2))
                ),
            ),
            priority=(TimelineFilmstripSamplePriority.INTERACTIVE if i == 0
                      else TimelineFilmstripSamplePriority.VISIBLE),
        )
        for i in range(samples)
    )
    owner = TimelineFilmstripOwner(max_workers=1)
    deliveries = []
    start = time.perf_counter()

    def accept(delivery):
        deliveries.append((time.perf_counter() - start, delivery))

    try:
        owner.subscribe_batch(requests, accept)
        deadline = time.monotonic() + timeout
        while sum(item.lifecycle.value == "ready"
                  for _elapsed, item in tuple(deliveries)) < samples:
            assert time.monotonic() < deadline, (
                "progressive filmstrip timed out"
            )
            assert not any(item.lifecycle.value == "failed"
                           for _elapsed, item in tuple(deliveries)), deliveries
            time.sleep(0.005)
        first_pixels = {}
        exact = []
        for elapsed, delivery in tuple(deliveries):
            if delivery.result.artifact is not None:
                first_pixels.setdefault(delivery.request.identity, elapsed)
            if delivery.lifecycle.value == "ready":
                exact.append(elapsed)
        return {
            "first_image_ms": round(min(first_pixels.values()) * 1000, 2),
            "visible_fill_ms": round(max(first_pixels.values()) * 1000, 2),
            "accurate_complete_ms": round(max(exact) * 1000, 2),
            "decoder_opens": owner.decoder_open_count,
            "samples": samples,
            "visible_seconds": visible_seconds,
            "sampling": "cell centres; P0 first cell, P1 remaining cells",
        }
    finally:
        owner.close()
        owner._executor.shutdown(wait=True)


def _preview_request(
    path: Path,
    *,
    probe,
    observation,
    canvas,
    sample_time: Time,
    generation: int,
    scale: Fraction,
):
    """Build the one-layer Program Preview demand the Workspace would issue."""

    from movix.core import (
        ClipBlendMode,
        ClipTransform,
        ConformPolicy,
        ProgramCanvas,
        TimeRange,
    )
    from movix.program import (
        ProgramExecutionWindowVideo,
        ProgramExecutionWindowVideoSample,
        ProgramSourceKey,
    )
    from movix.ui import PreviewLayerRequest, PreviewRequest

    stream = _video_stream(probe)
    target = local_media_target(str(path))
    binding = _binding(observation, stream.container_stream_index)
    video = ProgramExecutionWindowVideo(
        track_id="perf-track",
        clip_id="perf-clip",
        element_id="perf-element",
        source=ProgramSourceKey(
            asset_id="perf-asset",
            stream_id="perf-stream",
            kind=StreamKind.VIDEO,
        ),
        timeline_range=TimeRange(Time.zero(), Time.seconds(600)),
        source_range=TimeRange(Time.zero(), Time.seconds(600)),
        conform=ConformPolicy.NONE,
        frame_rate=None,
        declared_duration=Time.seconds(600),
        display_transform=stream.display_transform,
        transform=ClipTransform(scale=scale),
        opacity=Fraction(1),
        blend_mode=ClipBlendMode.NORMAL,
        media_target=target,
        binding=binding,
        media_revision=1,
    )
    sample = ProgramExecutionWindowVideoSample(
        video=video,
        program_time=sample_time,
        source_time=sample_time,
        sample_time=sample_time,
        source_frame=None,
    )
    layer = PreviewLayerRequest(
        track_id=video.track_id,
        clip_id=video.clip_id,
        element_id=video.element_id,
        asset_id=video.source.asset_id,
        stream_id=video.source.stream_id,
        media_target=target,
        binding=binding,
        source_revision=1,
        source_time=sample_time,
        sample_time=sample_time,
        source_frame=None,
        display_transform=video.display_transform,
        transform=video.transform,
        opacity=video.opacity,
        blend_mode=video.blend_mode,
        window_sample=sample,
        source_pixel_aspect_ratio=stream.pixel_aspect_ratio or Fraction(1, 1),
    )
    return PreviewRequest(
        generation=generation,
        timeline_id="perf-timeline",
        timeline_time=sample_time,
        canvas=canvas,
        layers=(layer,),
    )


def _preview_playback(
    path: Path,
    probe,
    observation,
    *,
    frames: int,
    frame_rate: Fraction,
    canvas_spec: str = "match-source",
    viewport: str = "1280x720",
    pacing_ms: float = 0.0,
) -> dict[str, object]:
    """Measure the production Program Preview frame path end to end.

    The demand is submitted to the Rust ``NativeVideoExecutor`` the formal
    Workspace Preview drives, and each delivery is then converted by the real
    Qt bridge (``movix.ui.qt.real_media._build_qt_frame``) and painted scaled
    into the monitor viewport. That makes the reported cost the actual Preview
    per-frame cost: decode, YUV->RGB color conversion, RGB24 copy, shared
    compositor, payload handoff, QImage build and the display consumption step.
    The per-stage split comes from the executor's own diagnostic counters, so a
    slow frame can be attributed instead of guessed.
    """

    if importlib.util.find_spec("PySide6") is None:
        return {"skipped": True, "reason": "PySide6 is not installed"}
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QGuiApplication, QImage, QPainter

    from movix.core import ProgramCanvas
    from movix.ui.qt import real_media

    application = QGuiApplication.instance() or QGuiApplication([])
    stream = _video_stream(probe)
    width = int(stream.coded_width_pixels or 0)
    height = int(stream.coded_height_pixels or 0)
    if width <= 0 or height <= 0:
        return {"skipped": True, "reason": "unknown coded source size"}
    if canvas_spec == "match-source":
        canvas = ProgramCanvas(width, height, Fraction(1, 1))
    else:
        canvas_width, canvas_height = canvas_spec.split("x")
        canvas = ProgramCanvas(
            int(canvas_width), int(canvas_height), Fraction(1, 1)
        )
    viewport_width, viewport_height = (
        int(value) for value in viewport.split("x")
    )
    module = real_media.load_native_module()
    executor = module.NativeVideoExecutor(1, 1)
    totals = {"total": [], "rust": [], "bridge": [], "consume": []}
    intervals: list[float] = []
    composed = 0
    stages = (0, 0, 0, 0, 0)
    deadline = None
    previous_end = None
    try:
        for index in range(frames):
            request = _preview_request(
                path,
                probe=probe,
                observation=observation,
                canvas=canvas,
                sample_time=Time.seconds(
                    Fraction(1, 1) + Fraction(index, 1) / frame_rate
                ),
                generation=1,
                scale=Fraction(1, 1),
            )
            demand = real_media.encode_native_video_demand(module, request)
            if pacing_ms > 0:
                if deadline is None:
                    deadline = time.perf_counter()
                wait = deadline - time.perf_counter()
                if wait > 0:
                    time.sleep(wait)
                deadline += pacing_ms / 1000.0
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
            arrived = time.perf_counter()
            frame = real_media._build_qt_frame(request, delivery)
            built = time.perf_counter()
            image = QImage(
                viewport_width,
                viewport_height,
                QImage.Format.Format_RGB888,
            )
            painter = QPainter(image)
            painter.setRenderHint(
                QPainter.RenderHint.SmoothPixmapTransform, True
            )
            painter.drawImage(
                QRectF(0, 0, viewport_width, viewport_height), frame.image
            )
            painter.end()
            consumed = time.perf_counter()
            totals["total"].append((consumed - started) * 1000.0)
            totals["rust"].append((arrived - started) * 1000.0)
            totals["bridge"].append((built - arrived) * 1000.0)
            totals["consume"].append((consumed - built) * 1000.0)
            if previous_end is not None:
                intervals.append((started - previous_end) * 1000.0)
            previous_end = consumed
            composed = max(composed, int(executor.frames_composed))
            stages = (
                executor.stage_decode_nanos,
                executor.stage_io_nanos,
                executor.stage_convert_nanos,
                executor.stage_pack_nanos,
                executor.stage_compose_nanos,
            )
    finally:
        executor.close()
    application.processEvents()
    if not totals["total"]:
        return {"skipped": True, "reason": "no Preview frames were produced"}
    per_frame = max(1, composed)
    stage_ms = {
        name: round(value / 1_000_000.0 / per_frame, 3)
        for name, value in zip(
            ("decode", "io", "color_conversion", "rgb24_copy", "compositor"),
            stages,
        )
    }
    budget = 1000.0 / float(frame_rate)

    def _summary(values: list[float]) -> dict[str, float]:
        ordered = sorted(values)
        return {
            "p50": round(statistics.median(ordered), 2),
            "p95": round(ordered[max(0, int(len(ordered) * 0.95) - 1)], 2),
            "max": round(ordered[-1], 2),
            "n": len(ordered),
        }

    total = _summary(totals["total"])
    return {
        "frames": frames,
        "frames_composed": composed,
        "source": f"{width}x{height}",
        "canvas": f"{canvas.width_pixels}x{canvas.height_pixels}",
        "viewport": f"{viewport_width}x{viewport_height}",
        "pacing_ms": pacing_ms,
        "per_frame_stage_ms": stage_ms,
        "per_frame_stage_sum_ms": round(sum(stage_ms.values()), 2),
        "wall_ms": {name: _summary(values) for name, values in totals.items()},
        "submit_interval_ms": _summary(intervals) if intervals else None,
        "late_frames": sum(
            1 for value in totals["total"] if value > budget
        ),
        "sustained_fps": round(1000.0 / total["p50"], 1) if total["p50"] else None,
        "program_frame_budget_ms": round(budget, 2),
        "holds_program_frame_rate": bool(total["p50"] <= budget),
        "scope": (
            "production NativeVideoExecutor + Qt bridge + monitor paint; "
            "stage split from the executor diagnostic counters"
        ),
    }


def _simultaneous_full_scan(
    path: Path,
    scope: MediaObservationScope,
    timeout: float,
):
    """Run the physical FULL_SCAN observation while another stage runs."""

    request = _observation_request(path, scope)
    owner = MediaObservationOwner()
    results: list[object] = []
    started = time.perf_counter()

    def run() -> None:
        owner.subscribe_batch(
            MediaObservationBatchRequest((request,)), results.append
        )

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    deadline = time.monotonic() + timeout
    while not results and time.monotonic() < deadline:
        time.sleep(0.01)
    wall = (time.perf_counter() - started) * 1000.0
    thread.join(timeout=5.0)
    owner.close()
    if not results:
        return {"status": "timeout", "wall_ms": None}
    return {"status": results[0].lifecycle.value, "wall_ms": round(wall, 1)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Movix media interaction baseline (diagnostic).",
    )
    parser.add_argument("--media", type=Path, default=DEFAULT_MEDIA)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--filmstrip-samples", type=int, default=10)
    parser.add_argument("--visible-seconds", type=float, default=6.0)
    parser.add_argument(
        "--scroll-seconds",
        type=float,
        default=12.0,
        help="source offset of the simulated scrolled viewport",
    )
    parser.add_argument(
        "--skip-full-scan",
        action="store_true",
        help="skip the physical full verification (expensive on 4K material)",
    )
    parser.add_argument(
        "--preview-frames",
        type=int,
        default=60,
        help="Preview frames to time on the production path (0 disables)",
    )
    parser.add_argument(
        "--preview-canvas",
        default="match-source",
        help="'match-source' or WxH for the Program canvas",
    )
    parser.add_argument(
        "--preview-viewport",
        default="1280x720",
        help="monitor viewport the accepted frame is painted into",
    )
    parser.add_argument(
        "--preview-pacing",
        type=float,
        default=0.0,
        help="target submit interval in ms (0 = back to back)",
    )
    parser.add_argument(
        "--concurrent-scan",
        action="store_true",
        help=(
            "run a full verification beside the Preview stage, plus the "
            "simultaneous-scan filmstrip variants"
        ),
    )
    parser.add_argument("--timeout", type=float, default=900.0)
    arguments = parser.parse_args(argv)
    path = arguments.media
    if not path.is_file():
        parser.error(f"media file does not exist: {path}")

    scope = _scope()
    run_started = time.time()
    quick = _quick_index(path, arguments.repeats)
    probe = quick["probe"]
    report: dict[str, object] = {
        "media": {"path": str(path), "size_bytes": path.stat().st_size},
        "environment": {
            "python": sys.version.split()[0],
            "platform": sys.platform,
        },
        "quick_index": quick["timing"],
        "configuration": {
            "repeats": arguments.repeats,
            "filmstrip_samples": arguments.filmstrip_samples,
            "visible_seconds": arguments.visible_seconds,
            "scroll_seconds": arguments.scroll_seconds,
        },
    }
    if arguments.skip_full_scan:
        report["full_verification"] = {"skipped": True}
    else:
        report["full_verification"] = _full_scan(path)["timing"]
    observation = _observe_quick(path)
    report["observation_reuse"] = _observation_reuse(
        path,
        scope=scope,
        timeout=arguments.timeout,
    )
    report["media_panel_card"] = _thumbnail(
        path,
        probe,
        observation,
        scope,
        timeout=arguments.timeout,
    )
    report["timeline_filmstrip"] = _filmstrip(
        path,
        probe,
        observation,
        scope,
        samples=arguments.filmstrip_samples,
        visible_seconds=arguments.visible_seconds,
        scroll_seconds=arguments.scroll_seconds,
        timeout=arguments.timeout,
    )
    report["timeline_progressive_filmstrip"] = _progressive_filmstrip(
        path, probe, observation, scope,
        samples=arguments.filmstrip_samples,
        visible_seconds=arguments.visible_seconds,
        timeout=arguments.timeout,
    )
    if arguments.concurrent_scan:
        scan = threading.Thread(
            target=lambda: report.__setitem__(
                "timeline_filmstrip_scan_competition",
                _simultaneous_full_scan(
                    path, _scope("filmstrip-scan"), arguments.timeout
                ),
            ),
            daemon=True,
        )
        scan.start()
        # Let the scan own its decoder threads before the Timeline demand is
        # issued, which is the reported wide-viewport case.
        time.sleep(0.2)
        report["timeline_progressive_filmstrip_with_scan"] = (
            _progressive_filmstrip(
                path, probe, observation, _scope("filmstrip"),
                samples=arguments.filmstrip_samples,
                visible_seconds=arguments.visible_seconds,
                timeout=arguments.timeout,
            )
        )
        scan.join(timeout=arguments.timeout)
    if arguments.preview_frames > 0:
        stream = _video_stream(probe)
        if arguments.concurrent_scan:
            scan_before = time.perf_counter()
            report["preview_scan_competition"] = _simultaneous_full_scan(
                path, _scope("preview-scan"), arguments.timeout
            )
            del scan_before
        report["preview_playback"] = _preview_playback(
            path,
            probe,
            observation,
            frames=arguments.preview_frames,
            frame_rate=(
                stream.frame_rate
                if stream.frame_rate is not None
                else Fraction(30, 1)
            ),
            canvas_spec=arguments.preview_canvas,
            viewport=arguments.preview_viewport,
            pacing_ms=arguments.preview_pacing,
        )
    else:
        report["preview_playback"] = {"skipped": True}
    report["duration_seconds"] = round(time.time() - run_started, 2)
    report["comparison"] = {
        "filmcraft": "not measured in this run",
        "note": (
            "FilmCraft must be run manually on the same machine, material, "
            "visible source range and thumbnail size; this harness cannot "
            "start it and never estimates its numbers."
        ),
    }
    arguments.report.parent.mkdir(parents=True, exist_ok=True)
    arguments.report.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True))
    print(f"\nreport written to {arguments.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
