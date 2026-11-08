"""Opt-in evidence for 4K Preview / seek / Timeline thumbnail interaction.

Measures the real production owners (``movix.media``) on one local file:

* quick import index and the first Preview frame;
* scrub latency (cold seeks, warm same-region re-seeks) and the GOP frame
  cache hit rate of an exact forward/backward scrub pattern;
* that a live interaction pause stops the physical ``FULL_SCAN`` from advancing
  and that releasing it resumes the same scan;
* Timeline filmstrip first image and full visible-window fill;
* proxy generation time and the decode cost of original vs proxy;
* the software versus hardware (``d3d11va``) decode cost including the
  GPU→CPU readback the Preview pipeline needs;
* the process peak working set across the Preview decode loop.

It is a diagnostic, not a product path: nothing in ``src/`` imports it, no
threshold is encoded, and it must not be added to default pytest. Running it
offscreen is not physical present, DPI, RHI or audio evidence.

Example (Windows, repository root)::

    python tools/perf/preview_4k_interaction/main.py \
        --media tests/.tmp/preview-seek-perf-4k/fixture/large_4k_long_gop.mp4

The default report path is
``tests/.tmp/preview-seek-perf-4k/report.json``: disposable task data.
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from fractions import Fraction
import json
from pathlib import Path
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
    MediaObservationScope,
    PreviewDecodeMeasurement,
    PreviewFrameCache,
    PreviewFrameCacheKey,
    PreviewSourceDecodeFacts,
    PreviewVideoSource,
    ProxyBinding,
    ProxyMediaOwner,
    ProxySpec,
    TimelineFilmstripOwner,
    TimelineFilmstripSampleIdentity,
    TimelineFilmstripSamplePriority,
    TimelineFilmstripSampleRequest,
    background_decode_pause,
    background_decode_pause_depth,
    decode_priority_snapshot,
    generate_proxy_media,
    local_media_target,
    MediaLocationObservation,
    MediaUriKind,
    observe_media_target,
    open_preview_video_session,
    preview_decode_diagnostics,
    probe_local_media,
    probe_preview_decode_capability,
    select_preview_decode_backend,
)

DEFAULT_MEDIA = (
    REPO_ROOT
    / "tests"
    / ".tmp"
    / "preview-seek-perf-4k"
    / "fixture"
    / "large_4k_long_gop.mp4"
)
DEFAULT_REPORT = (
    REPO_ROOT
    / "tests"
    / ".tmp"
    / "preview-seek-perf-4k"
    / "report.json"
)


def _scope(name: str) -> MediaObservationScope:
    return MediaObservationScope(
        tab_id=f"tab-{name}",
        session_id=f"session-{name}",
        runtime_id=f"runtime-{name}",
        runtime_generation=1,
        project_id="project-preview-perf",
        project_revision=0,
        source_context_id="source-context-preview-perf",
        source_context_revision=0,
    )


def _stats(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)
    if not ordered:
        return {}
    index = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    return {
        "runs": len(ordered),
        "median_ms": round(statistics.median(ordered), 2),
        "p95_ms": round(ordered[index], 2),
        "slowest_ms": round(ordered[-1], 2),
        "fastest_ms": round(ordered[0], 2),
    }


def _timed(action: Callable[[], object]) -> tuple[object, float]:
    start = time.perf_counter()
    value = action()
    return value, (time.perf_counter() - start) * 1_000.0


def _binding(format_stream_id: int | None = None) -> ContainerStreamBinding:
    return ContainerStreamBinding(0, StreamKind.VIDEO, format_stream_id)


def _video_stream(probe):
    return next(
        stream for stream in probe.streams if stream.kind is StreamKind.VIDEO
    )


def _physical_stream(observation, index: int):
    return next(
        value
        for value in observation.revision_signature.physical_streams
        if value.container_stream_index == index
    )


def _peak_working_set_bytes() -> int | None:
    if sys.platform != "win32":
        return None

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    handle = kernel32.OpenProcess(
        0x1000,
        False,
        kernel32.GetCurrentProcessId(),
    )
    if not handle:
        return None
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
        wintypes.DWORD,
    ]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    try:
        ok = psapi.GetProcessMemoryInfo(
            handle,
            ctypes.byref(counters),
            counters.cb,
        )
    finally:
        kernel32.CloseHandle(handle)
    return int(counters.PeakWorkingSetSize) if ok else None


def _preview_frame_ms(path: Path, count: int = 30) -> dict[str, object]:
    source = PreviewVideoSource(path, _binding())
    session = open_preview_video_session(source)
    samples: list[float] = []
    try:
        first, first_ms = _timed(lambda: session.decode_at(Time.zero(), generation=0))
        for index in range(1, count):
            target = Time.seconds(Fraction(index, 30))
            started = time.perf_counter()
            session.decode_at(target, generation=0)
            samples.append((time.perf_counter() - started) * 1_000.0)
    finally:
        session.close()
    assert first is not None
    return {
        "first_frame_ms": round(first_ms, 2),
        "sequential": _stats(samples),
    }


def _scrub_measurements(path: Path, revision: str) -> dict[str, object]:
    """Cold long-GOP seeks, then the same region again through the cache."""

    source = PreviewVideoSource(path, _binding())
    cache = PreviewFrameCache()
    targets = [Fraction(2) + Fraction(index, 30) for index in range(12)]
    targets += [Fraction(2) + Fraction(index, 30) for index in reversed(range(12))]

    cold_session = open_preview_video_session(
        source,
        frame_cache=cache,
        media_revision=revision,
    )
    cold: list[float] = []
    try:
        for index, target in enumerate(targets):
            started = time.perf_counter()
            cold_session.decode_at(Time.seconds(target), generation=index)
            cold.append((time.perf_counter() - started) * 1_000.0)
    finally:
        cold_session.close()
    after_cold = cache.stats()

    warm_session = open_preview_video_session(
        source,
        frame_cache=cache,
        media_revision=revision,
    )
    warm: list[float] = []
    try:
        for index, target in enumerate(targets):
            started = time.perf_counter()
            warm_session.decode_at(Time.seconds(target), generation=100 + index)
            warm.append((time.perf_counter() - started) * 1_000.0)
    finally:
        warm_session.close()
    after_warm = cache.stats()
    hits = after_warm.hits - after_cold.hits
    total = hits + (after_warm.misses - after_cold.misses)
    return {
        "cold_seeks": _stats(cold),
        "warm_reseeks": _stats(warm),
        "cache_hit_rate": round(hits / total, 3) if total else 0.0,
        "cache_hits": hits,
        "cache_misses": after_warm.misses - after_cold.misses,
        "cache_bytes": after_warm.bytes_used,
        "cache_frames": after_warm.frames,
        "alike_identity_probe": PreviewFrameCacheKey(
            source_identity=str(path),
            media_revision=revision,
            binding=_binding(),
            presentation_time=Time.seconds(Fraction(2)),
            raster_scale=Fraction(1),
        ).source_identity,
    }


def _full_scan_pause(path: Path, hold_seconds: float = 1.0) -> dict[str, object]:
    result: dict[str, object] = {}
    pause = background_decode_pause("perf_probe")
    finished = threading.Event()
    timings: dict[str, float] = {}

    def scan() -> None:
        started = time.perf_counter()
        probe_local_media(path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
        timings["scan_ms"] = (time.perf_counter() - started) * 1_000.0
        finished.set()

    thread = threading.Thread(target=scan, daemon=True)
    try:
        thread.start()
        parked = finished.wait(hold_seconds)
        result["completed_while_paused"] = parked
        result["pause_depth"] = background_decode_pause_depth()
        result["pause_deferrals_while_paused"] = (
            decode_priority_snapshot()["pause_deferrals"]
        )
    finally:
        pause.release()
    assert finished.wait(600.0), "the paused full scan never resumed"
    thread.join(timeout=5.0)
    result["scan_ms"] = round(timings.get("scan_ms", 0.0), 2)
    result["pause_depth_after"] = background_decode_pause_depth()
    return result


def _filmstrip(
    path: Path,
    observation,
    *,
    cells: int = 10,
    visible_seconds: float = 4.0,
) -> dict[str, object]:
    """Legacy original-only filmstrip timing (kept for continuity)."""

    fill = _filmstrip_fill(
        path,
        observation,
        cells=cells,
        visible_seconds=visible_seconds,
    )
    return {
        "first_image_ms": fill["first_image_ms"],
        "visible_window_fill_ms": fill["accurate_ms"],
        "cells": cells,
        "deliveries": fill["deliveries"],
        "cache_hits": fill["statistics"]["memory_cache_hits"],
    }


def _filmstrip_stream_facts(observation, binding, index: int):
    """Media-side stream facts of the observed stream (proxy verification)."""

    from movix.app.runtime_decode_source import decode_stream_facts
    from movix.media import TimelineFilmstripStreamFacts

    for stream in decode_stream_facts(observation, asset_id="asset-perf"):
        if stream.container_stream_index != index:
            continue
        return TimelineFilmstripStreamFacts(
            container_stream_index=stream.container_stream_index,
            format_stream_id=stream.format_stream_id,
            coded_width_pixels=stream.coded_width,
            coded_height_pixels=stream.coded_height,
            pixel_aspect_ratio=stream.pixel_aspect_ratio,
            presentation_start=Time.seconds(stream.presentation_start),
            duration=(
                None if stream.duration is None else Time.seconds(stream.duration)
            ),
            frame_rate_mode=stream.frame_rate_mode,
            declared_frame_rate=stream.declared_frame_rate,
            display_rotation_degrees_cw=stream.display_rotation_degrees_cw,
            mirrored_horizontally=stream.mirrored_horizontally,
            color_primaries=stream.color_primaries,
            color_transfer=stream.color_transfer,
            color_matrix=stream.color_matrix,
            color_range=stream.color_range,
        )
    raise SystemExit("the perf fixture has no usable video stream")


def _filmstrip_identities(
    path: Path,
    observation,
    *,
    cells: int,
    visible_seconds: float,
    first_cell: int = 0,
) -> tuple[TimelineFilmstripSampleIdentity, ...]:
    signature = _physical_stream(observation, 0)
    offset = signature.presentation_offset
    step = Fraction(visible_seconds) / cells
    facts = _filmstrip_stream_facts(
        observation, _binding(signature.format_stream_id), 0
    )
    return tuple(
        TimelineFilmstripSampleIdentity(
            asset_id="asset-perf",
            stream_id="video-stream-0",
            target=local_media_target(str(path)),
            binding=_binding(signature.format_stream_id),
            media_revision=1,
            revision_signature=observation.revision_signature,
            source_presentation_time=(
                offset + Time.seconds(step * (first_cell + index))
            ),
            presentation_offset=offset,
            display_transform=VideoDisplayTransform(),
            display_width_pixels=96,
            display_height_pixels=54,
            implementation_revision=1,
            stream_facts=facts,
        )
        for index in range(cells)
    )


def _filmstrip_fill(
    path: Path,
    observation,
    *,
    cells: int = 10,
    visible_seconds: float = 4.0,
    first_cell: int = 0,
    decode_source_port: object | None = None,
    disk_cache_directory: Path | None = None,
    concurrent_full_scan: bool = False,
    timeout_seconds: float = 240.0,
) -> dict[str, object]:
    """Fill one visible window and report first image, fill and refinement."""

    identities = _filmstrip_identities(
        path,
        observation,
        cells=cells,
        visible_seconds=visible_seconds,
        first_cell=first_cell,
    )
    scope = _scope(f"filmstrip-{first_cell}-{cells}")
    requests = tuple(
        TimelineFilmstripSampleRequest(
            scope=scope,
            generation=1,
            identity=identity,
            priority=TimelineFilmstripSamplePriority.VISIBLE,
            progressive=True,
        )
        for identity in identities
    )
    owner = TimelineFilmstripOwner(
        max_workers=1,
        disk_cache_directory=disk_cache_directory,
        max_disk_cache_bytes=256 * 1024 * 1024,
        decode_source_port=decode_source_port,
    )
    deliveries: list[object] = []
    scan_thread: threading.Thread | None = None
    if concurrent_full_scan:
        def scan() -> None:
            probe_local_media(
                path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
            )

        scan_thread = threading.Thread(target=scan, daemon=True)
        scan_thread.start()
    started = time.perf_counter()
    first_image_ms: float | None = None
    fill_ms: float | None = None
    accurate_ms: float | None = None
    try:
        owner.subscribe_batch(requests, deliveries.append)
        with_images: set[str] = set()
        accurate: set[str] = set()
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            for delivery in deliveries:
                token = delivery.subscription_id
                artifact = delivery.result.artifact
                if artifact is None:
                    continue
                if first_image_ms is None:
                    first_image_ms = (time.perf_counter() - started) * 1_000.0
                with_images.add(token)
                if not artifact.is_preview:
                    accurate.add(token)
            if fill_ms is None and len(with_images) >= cells:
                fill_ms = (time.perf_counter() - started) * 1_000.0
            if accurate_ms is None and len(accurate) >= cells:
                accurate_ms = (time.perf_counter() - started) * 1_000.0
                break
            time.sleep(0.002)
        statistics = owner.decode_source_statistics()
        provenance = sorted(
            {
                delivery.result.artifact.decode_source_kind or "unknown"
                for delivery in deliveries
                if delivery.result.artifact is not None
            }
        )
        fallbacks = sorted(
            {
                delivery.result.artifact.decode_source.fallback_reason
                for delivery in deliveries
                if delivery.result.artifact is not None
                and delivery.result.artifact.decode_source is not None
                and delivery.result.artifact.decode_source.fallback_reason
                is not None
            }
        )
        previews = sum(
            1
            for delivery in deliveries
            if delivery.result.artifact is not None
            and delivery.result.artifact.is_preview
        )
    finally:
        owner.close()
        owner._executor.shutdown(wait=True)
    if scan_thread is not None:
        scan_thread.join(timeout=600.0)
    return {
        "cells": cells,
        "first_image_ms": round(first_image_ms or 0.0, 2),
        "fill_ms": round(fill_ms or 0.0, 2),
        "accurate_ms": round(accurate_ms or 0.0, 2),
        "deliveries": len(deliveries),
        "preview_deliveries": previews,
        "provenance": provenance,
        "fallback_reasons": fallbacks,
        "statistics": statistics,
    }


def _filmstrip_decode_sources(
    path: Path,
    observation,
    work_dir: Path,
) -> dict[str, object]:
    """Timeline filmstrip through the original and the verified proxy.

    Every row is one visible window filled by the production owner:
    ``original``/``proxy`` cold fills, warm cache hits of the same window, a
    window whose proxy is still generating, a fill concurrent with a real
    ``FULL_SCAN``, returning to an already loaded region and the fallback that
    runs after the proxy file disappears. Nothing here is physical present,
    DPI, RHI or a release gate.
    """

    from movix.app.runtime_decode_source import (
        RuntimeDecodeSourceResolver,
        TimelineFilmstripDecodeSourceAdapter,
    )
    from movix.media import (
        ProxyBinding,
        ProxyMediaOwner,
        plan_proxy_spec,
    )

    from movix.app.runtime_decode_source import media_revision_identity

    proxy_directory = work_dir / "timeline-proxies"
    proxy_owner = ProxyMediaOwner(proxy_directory)
    resolver = RuntimeDecodeSourceResolver(proxy_owner)
    adapter = TimelineFilmstripDecodeSourceAdapter(resolver)
    spec = plan_proxy_spec(3840, 2160).spec
    assert spec is not None
    # The resolver keys a proxy by the observed media revision identity, so the
    # published binding must use exactly the same one.
    revision = media_revision_identity(observation.revision_signature)
    binding = ProxyBinding(path, revision, spec)
    original_cache = work_dir / "filmstrip-cache-original"
    proxy_cache = work_dir / "filmstrip-cache-proxy"
    for directory in (original_cache, proxy_cache):
        if directory.exists():
            import shutil

            shutil.rmtree(directory)

    result: dict[str, object] = {}
    result["original_cold"] = _filmstrip_fill(
        path, observation, decode_source_port=None
    )
    proxy_owner.mark_generating(binding)
    result["proxy_generating"] = _filmstrip_fill(
        path, observation, decode_source_port=adapter
    )
    plan = proxy_owner.plan(binding)
    assert plan is not None
    target, generation_ms = _timed(lambda: generate_proxy_media(plan))
    proxy_owner.mark_ready(
        binding, target, byte_size=target.stat().st_size
    )
    result["proxy_generation_ms"] = round(generation_ms, 2)
    result["proxy_bytes"] = target.stat().st_size
    result["proxy_record_state"] = proxy_owner.record(binding).state.value

    result["proxy_cold"] = _filmstrip_fill(
        path, observation, decode_source_port=adapter
    )
    result["proxy_cache_fill"] = _filmstrip_fill(
        path,
        observation,
        decode_source_port=adapter,
        disk_cache_directory=proxy_cache,
    )
    result["proxy_cache_hit"] = _filmstrip_fill(
        path,
        observation,
        decode_source_port=adapter,
        disk_cache_directory=proxy_cache,
    )
    result["original_cache_fill"] = _filmstrip_fill(
        path,
        observation,
        decode_source_port=None,
        disk_cache_directory=original_cache,
    )
    result["original_cache_hit"] = _filmstrip_fill(
        path,
        observation,
        decode_source_port=None,
        disk_cache_directory=original_cache,
    )
    result["original_cache_miss"] = _filmstrip_fill(
        path, observation, decode_source_port=None
    )
    result["proxy_cache_miss"] = _filmstrip_fill(
        path, observation, decode_source_port=adapter
    )
    result["concurrent_full_scan"] = _filmstrip_fill(
        path,
        observation,
        decode_source_port=adapter,
        concurrent_full_scan=True,
    )
    result["proxy_return_to_loaded"] = _filmstrip_fill(
        path,
        observation,
        decode_source_port=adapter,
        disk_cache_directory=proxy_cache,
        first_cell=10,
    )
    result["proxy_return_to_loaded_again"] = _filmstrip_fill(
        path,
        observation,
        decode_source_port=adapter,
        disk_cache_directory=proxy_cache,
        first_cell=10,
    )
    for name in ("proxy_cold", "proxy_cache_miss", "concurrent_full_scan"):
        row = result[name]
        assert isinstance(row, dict)
        if "proxy" not in row["provenance"]:
            raise SystemExit(
                f"{name} never decoded from the proxy: {row['provenance']}"
            )
    proxy_owner.invalidate(path)
    result["proxy_invalidated_state"] = proxy_owner.record(binding).state.value
    result["proxy_fallback_after_invalidation"] = _filmstrip_fill(
        path, observation, decode_source_port=adapter
    )
    result["resolver_diagnostics"] = resolver.diagnostics()
    return result


def _proxy(path: Path, revision: str, work_dir: Path) -> dict[str, object]:
    owner = ProxyMediaOwner(work_dir / "proxies")
    spec = proxy_spec_for_ok(path)
    binding = ProxyBinding(path, revision, spec)
    plan = owner.plan(binding)
    assert plan is not None
    owner.mark_generating(binding)
    target, generation_ms = _timed(lambda: generate_proxy_media(plan))
    record = owner.mark_ready(
        binding,
        target,
        byte_size=target.stat().st_size,
    )
    original_decode = _preview_frame_ms(path, count=10)
    proxy_decode = _preview_frame_ms(target, count=10)
    return {
        "generation_ms": round(generation_ms, 2),
        "proxy_bytes": record.byte_size,
        "proxy_height": spec.target_height,
        "gop_frames": spec.gop_frames,
        "original_first_frame_ms": original_decode["first_frame_ms"],
        "proxy_first_frame_ms": proxy_decode["first_frame_ms"],
        "original_sequential": original_decode["sequential"],
        "proxy_sequential": proxy_decode["sequential"],
    }


def proxy_spec_for_ok(path: Path) -> ProxySpec:
    """The proxy spec of the measured 3840x2160 fixture (bounded output box)."""

    from movix.media import plan_proxy_spec

    spec = plan_proxy_spec(3840, 2160).spec
    assert spec is not None, "the 4K fixture must produce a proxy spec"
    return spec


def _decode_backend_comparison(path: Path, frames: int = 20) -> dict[str, object]:
    try:
        import av
    except ModuleNotFoundError:  # pragma: no cover - optional
        return {"unavailable": "pyav"}

    def measure(hwaccel: str | None) -> dict[str, float]:
        options = {} if hwaccel is None else {"hwaccel": hwaccel}
        container = av.open(str(path), options=options)
        try:
            stream = container.streams.video[0]
            stream.thread_type = "AUTO"
            container.seek(0)
            samples: list[float] = []
            seen = 0
            for frame in container.decode(stream):
                started = time.perf_counter()
                # The Preview pipeline needs RGB24 on the CPU, so the readback
                # is part of the measured cost of an "accelerated" decode.
                frame.reformat(format="rgb24")
                samples.append((time.perf_counter() - started) * 1_000.0)
                seen += 1
                if seen >= frames:
                    break
            return _stats(samples)
        finally:
            container.close()

    software = measure(None)
    hardware: dict[str, object]
    try:
        hardware = measure("d3d11va")
    except Exception as error:  # pragma: no cover - host without d3d11va
        hardware = {"error": f"{type(error).__name__}: {error}"}
    decision = None
    if "median_ms" in hardware and software.get("median_ms"):
        facts = PreviewSourceDecodeFacts("h264", 3840, 2160)
        measurement = PreviewDecodeMeasurement(
            "d3d11va",
            float(software["median_ms"]),
            float(hardware["median_ms"]),
            sample=path.name,
        )
        capability = select_preview_decode_backend(
            facts,
            hardware_available=True,
            measurement=measurement,
        )
        decision = preview_decode_diagnostics(capability)
    facts = PreviewSourceDecodeFacts("h264", 3840, 2160)
    return {
        "software": software,
        "hardware": hardware,
        "decision": decision,
        "probe": preview_decode_diagnostics(
            probe_preview_decode_capability(facts)
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, default=DEFAULT_MEDIA)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--frames", type=int, default=30)
    args = parser.parse_args()
    path = args.media.resolve()
    if not path.exists():
        raise SystemExit(f"media not found: {path}")
    work_dir = args.output.parent
    work_dir.mkdir(parents=True, exist_ok=True)
    revision = f"perf-{int(path.stat().st_mtime)}-{path.stat().st_size}"

    report: dict[str, object] = {"media": str(path)}
    probe, quick_ms = _timed(
        lambda: probe_local_media(path, cadence_probe_mode=CadenceProbeMode.NONE)
    )
    report["quick_import_ms"] = round(quick_ms, 2)
    report["preview"] = _preview_frame_ms(path, count=args.frames)
    report["scrub"] = _scrub_measurements(path, revision)
    target = local_media_target(str(path))
    observation = observe_media_target(
        "perf-full-scan",
        target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    report["full_scan_pause"] = _full_scan_pause(path)
    report["timeline"] = _filmstrip(path, observation)
    report["timeline_decode_sources"] = _filmstrip_decode_sources(
        path, observation, work_dir
    )
    report["proxy"] = _proxy(path, revision, work_dir)
    report["decode_backend"] = _decode_backend_comparison(path)
    peak = _peak_working_set_bytes()
    report["peak_working_set_bytes"] = peak
    report["peak_working_set_mb"] = (
        None if peak is None else round(peak / (1024 * 1024), 1)
    )
    args.output.write_text(
        json.dumps(report, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
