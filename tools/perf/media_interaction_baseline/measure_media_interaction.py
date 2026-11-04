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
import statistics
import sys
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
