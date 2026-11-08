"""Opt-in evidence for the generic proxy trigger policy on one real file.

This script measures the *product owners*, not a parallel implementation:

* the import prediction (``movix.media.proxy_policy.evaluate_proxy_trigger``)
  from the real quick observation of the source, with its reasons, unknowns and
  policy version;
* the real session policy and the real generation scheduler
  (``ProxyPolicyOwner`` above ``ProxyGenerationScheduler``), so "generation
  started" is the same request the Media Panel makes;
* the proxy artefact and its verification through ``ProxyMediaOwner`` and
  ``RuntimeDecodeSourceResolver`` (source kind, spec, raster, generator version);
* Program Preview decode cost for the original and the proxy through the one
  Rust ``NativeVideoExecutor`` the Qt adapter submits to, for sequential
  playback and for seeks, plus the executor's GOP frame cache behaviour;
* the process peak working set over the whole run.

It is a diagnostic: nothing in ``src/`` imports it, no threshold lives here, and
it is never part of default pytest. Offscreen/native results are not physical
present, DPI, RHI, audio or target-device performance evidence.

Example (repository root)::

    python tools/perf/proxy_policy_validation/main.py \
        --source "C:/Users/xin/Videos/screen-recording.mp4"

The report is written under ``tests/.tmp/proxy-policy/perf/report.json``
(disposable task data).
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
import time

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from movix.app import (  # noqa: E402
    DecodeStreamRequest,
    ProxyGenerationScheduler,
    ProxyPolicyOwner,
    ProxySourceContext,
    ProxyWorkState,
    RuntimeDecodeSourceResolver,
)
from movix.media import (  # noqa: E402
    CadenceProbeMode,
    ProbedVideoStream,
    ProxyBinding,
    ProxyMediaFacts,
    ProxyMediaOwner,
    plan_proxy_spec,
    probe_local_media,
)
from movix.media._native import load_native_module  # noqa: E402
from movix.media.proxy import proxy_facts_from_probe  # noqa: E402

DEFAULT_SOURCE = Path("C:/Users/xin/Videos/屏幕录制 2026-11-01 135759.mp4")
PREVIEW_4K_TOOL = (
    REPO_ROOT
    / "tools"
    / "perf"
    / "preview_4k_interaction"
    / "main.py"
)
DEFAULT_WORK_DIR = REPO_ROOT / "tests" / ".tmp" / "proxy-policy" / "perf"


def _peak_working_set_bytes() -> tuple[int | None, int | None]:
    """(peak, current) working set of this process on Windows."""

    if sys.platform != "win32":
        return None, None
    try:
        from ctypes import Structure, sizeof

        class _ProcessMemoryCounters(Structure):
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

        counters = _ProcessMemoryCounters()
        counters.cb = sizeof(counters)
        process = ctypes.windll.kernel32.GetCurrentProcess()
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
            process, ctypes.byref(counters), counters.cb
        ):
            return None, None
        return int(counters.PeakWorkingSetSize), int(counters.WorkingSetSize)
    except Exception:  # pragma: no cover - diagnostics only
        return None, None


def _stats(samples: list[float]) -> dict[str, float]:
    if not samples:
        return {}
    ordered = sorted(samples)
    index = min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))
    return {
        "count": len(samples),
        "median_ms": round(statistics.median(samples), 2),
        "p95_ms": round(ordered[index], 2),
        "min_ms": round(ordered[0], 2),
        "max_ms": round(ordered[-1], 2),
    }


def _video_stream(probe) -> ProbedVideoStream:
    return next(
        stream
        for stream in probe.streams
        if isinstance(stream, ProbedVideoStream)
    )


def _frame_rate(stream: ProbedVideoStream) -> Fraction:
    rate = stream.frame_rate
    if rate is None:
        return Fraction(30)
    return Fraction(rate.numerator, rate.denominator)


def _policy_context(
    *,
    path: Path,
    stream: ProbedVideoStream,
    revision: str,
    scope: str = "perf-proxy-policy",
) -> ProxySourceContext:
    rate = (
        stream.declared_frame_rate
        if stream.declared_frame_rate is not None
        else stream.frame_rate
    )
    return ProxySourceContext(
        scope=scope,
        asset_id="perf-asset",
        original_path=path,
        media_revision=revision,
        coded_width=int(stream.coded_width_pixels or 0),
        coded_height=int(stream.coded_height_pixels or 0),
        pixel_aspect_ratio=(
            Fraction(1)
            if stream.pixel_aspect_ratio is None
            else stream.pixel_aspect_ratio
        ),
        rotation_degrees_cw=int(stream.display_transform.rotation_degrees_cw),
        declared_frame_rate=(
            None
            if rate is None
            else Fraction(rate.numerator, rate.denominator)
        ),
        # A quick observation never proves cadence: the header rate is a hint.
        frame_rate_proven=False,
        codec=stream.codec,
        bit_depth=stream.bit_depth,
        chroma_subsampling=stream.chroma_subsampling,
        color_transfer=stream.color.transfer,
    )


def _decode_request(
    *,
    path: Path,
    stream: ProbedVideoStream,
    facts: ProxyMediaFacts,
    revision: str,
) -> DecodeStreamRequest:
    return DecodeStreamRequest(
        asset_id="perf-asset",
        original_path=path,
        media_revision=revision,
        container_stream_index=stream.container_stream_index,
        format_stream_id=stream.format_stream_id,
        coded_width=int(stream.coded_width_pixels or 0),
        coded_height=int(stream.coded_height_pixels or 0),
        pixel_aspect_ratio=(
            Fraction(1)
            if stream.pixel_aspect_ratio is None
            else stream.pixel_aspect_ratio
        ),
        display_rotation_degrees_cw=int(
            stream.display_transform.rotation_degrees_cw
        ),
        mirrored_horizontally=bool(
            stream.display_transform.mirrored_horizontally
        ),
        color_primaries=stream.color.primaries,
        color_transfer=stream.color.transfer,
        color_matrix=stream.color.matrix,
        color_range=(
            None if stream.color.range is None else stream.color.range.value
        ),
        required_start=Fraction(0),
        original_facts=facts,
    )


def _wait_for_terminal(scheduler, asset_id: str, timeout_s: float):
    deadline = time.monotonic() + timeout_s
    status = scheduler.status(asset_id)
    while time.monotonic() < deadline:
        status = scheduler.status(asset_id)
        if status.is_terminal:
            return status
        time.sleep(0.2)
    return status


def _native_demand(
    module,
    *,
    path: Path,
    revision: int,
    kind: str,
    canvas: tuple[int, int],
    program_seconds: Fraction,
    source_seconds: Fraction,
    scale: Fraction = Fraction(1),
):
    video = module.NativeExecutionWindowVideo(
        clip_id="perf-clip",
        asset_id="perf-asset",
        stream_id="perf-stream",
        media_path=str(path),
        container_stream_index=0,
        binding_kind="video",
        media_revision=revision,
        canvas_width_pixels=canvas[0],
        canvas_height_pixels=canvas[1],
        canvas_pixel_aspect_num=1,
        canvas_pixel_aspect_den=1,
        decode_source_kind=kind,
    )
    layer = module.NativeVideoLayerDemand(
        video,
        source_num=source_seconds.numerator,
        source_den=source_seconds.denominator,
        sample_num=source_seconds.numerator,
        sample_den=source_seconds.denominator,
        source_pixel_aspect_num=1,
        source_pixel_aspect_den=1,
        source_frame=None,
    )
    return module.NativeVideoDemand(
        [layer],
        generation=1,
        timeline_id="perf-timeline",
        program_num=program_seconds.numerator,
        program_den=program_seconds.denominator,
        preview_scale_num=scale.numerator,
        preview_scale_den=scale.denominator,
    )


def _run_demand(executor, demand, serial: int) -> float:
    """Submit one authoritative demand and wait for its delivered frame."""

    started = time.perf_counter()
    ready = executor.submit(demand, serial)
    if ready is not None and ready.kind == "error":
        raise RuntimeError(f"{ready.code}: {ready.message}")
    while True:
        delivery = executor.run_next()
        if delivery is None:
            break
        if delivery.serial != serial:
            continue
        if delivery.kind == "error":
            raise RuntimeError(f"{delivery.code}: {delivery.message}")
        if delivery.kind == "finished":
            break
    return (time.perf_counter() - started) * 1_000.0


def _preview_measurements(
    *,
    module,
    path: Path,
    kind: str,
    revision: int,
    fps: Fraction,
    frames: int,
    seeks: int,
    canvas: tuple[int, int],
) -> dict[str, object]:
    executor = module.NativeVideoExecutor(1, 1)
    sequential: list[float] = []
    serial = 1
    try:
        first_ms = _run_demand(
            executor,
            _native_demand(
                module,
                path=path,
                revision=revision,
                kind=kind,
                canvas=canvas,
                program_seconds=Fraction(0),
                source_seconds=Fraction(0),
            ),
            serial,
        )
        serial += 1
        for index in range(1, frames):
            seconds = Fraction(index) / fps
            sequential.append(
                _run_demand(
                    executor,
                    _native_demand(
                        module,
                        path=path,
                        revision=revision,
                        kind=kind,
                        canvas=canvas,
                        program_seconds=seconds,
                        source_seconds=seconds,
                    ),
                    serial,
                )
            )
            serial += 1
        cold_seeks: list[float] = []
        warm_seeks: list[float] = []
        span = Fraction(frames) / fps
        for index in range(seeks):
            target = span + span * Fraction(index)
            cold_seeks.append(
                _run_demand(
                    executor,
                    _native_demand(
                        module,
                        path=path,
                        revision=revision,
                        kind=kind,
                        canvas=canvas,
                        program_seconds=target,
                        source_seconds=target,
                    ),
                    serial,
                )
            )
            serial += 1
        for index in range(seeks):
            target = span + span * Fraction(index)
            warm_seeks.append(
                _run_demand(
                    executor,
                    _native_demand(
                        module,
                        path=path,
                        revision=revision,
                        kind=kind,
                        canvas=canvas,
                        program_seconds=target,
                        source_seconds=target,
                    ),
                    serial,
                )
            )
            serial += 1
        return {
            "first_frame_ms": round(first_ms, 2),
            "sequential": _stats(sequential),
            "cold_seek": _stats(cold_seeks),
            "warm_reseek": _stats(warm_seeks),
            "gop_cache": {
                "hits": int(executor.gop_cache_hits),
                "misses": int(executor.gop_cache_misses),
                "frames": int(executor.gop_cache_frames),
                "bytes": int(executor.gop_cache_bytes),
                "seeks": int(executor.seek_count),
            },
        }
    finally:
        executor.close()


class _ModePinnedFilmstripPort:
    """Filmstrip decode-source port of one pinned session proxy mode."""

    def __init__(self, adapter: object, mode) -> None:
        self._adapter = adapter
        self._mode = mode

    def resolve_filmstrip_decode_source(
        self,
        identity,
        *,
        original_path,
        latest_source_time,
        proxy_mode=None,
    ):
        del proxy_mode
        return self._adapter.resolve_filmstrip_decode_source(
            identity,
            original_path=original_path,
            latest_source_time=latest_source_time,
            proxy_mode=self._mode,
        )


def _filmstrip_evidence(
    *,
    source: Path,
    observation,
    owner: ProxyMediaOwner,
    work_dir: Path,
    cells: int = 8,
) -> dict[str, object]:
    """Timeline work of this Asset: original, verified proxy and ``off``.

    The rows use the production ``TimelineFilmstripOwner`` through the same
    adapter the Qt Timeline consumes, so the reported provenance is the decode
    source the Timeline actually used.
    """

    import importlib.util

    from movix.app import RuntimeDecodeSourceResolver
    from movix.app.runtime_decode_source import TimelineFilmstripDecodeSourceAdapter
    from movix.media import ProxyMode

    spec = importlib.util.spec_from_file_location(
        "movix_preview_4k_interaction_perf", PREVIEW_4K_TOOL
    )
    if spec is None or spec.loader is None:  # pragma: no cover - diagnostics
        return {"unavailable": "preview_4k_interaction tool"}
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    resolver = RuntimeDecodeSourceResolver(owner)
    adapter = TimelineFilmstripDecodeSourceAdapter(resolver)
    rows: dict[str, object] = {}
    visible_seconds = 4.0
    rows["original"] = module._filmstrip_fill(
        source,
        observation,
        cells=cells,
        visible_seconds=visible_seconds,
    )
    rows["proxy"] = module._filmstrip_fill(
        source,
        observation,
        cells=cells,
        visible_seconds=visible_seconds,
        first_cell=cells,
        decode_source_port=adapter,
    )
    rows["off"] = module._filmstrip_fill(
        source,
        observation,
        cells=cells,
        visible_seconds=visible_seconds,
        first_cell=2 * cells,
        decode_source_port=_ModePinnedFilmstripPort(adapter, ProxyMode.OFF),
    )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help="real media file to validate",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=DEFAULT_WORK_DIR,
        help="disposable directory for the proxy cache and the report",
    )
    parser.add_argument("--frames", type=int, default=30)
    parser.add_argument("--seeks", type=int, default=6)
    parser.add_argument(
        "--filmstrip",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="also measure the real Timeline filmstrip work of this Asset",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=7200.0,
        help="generation timeout in seconds",
    )
    args = parser.parse_args(argv)

    source = args.source
    if not source.is_file():
        print(f"source not found: {source}", file=sys.stderr)
        return 2
    work_dir = args.work_dir
    work_dir.mkdir(parents=True, exist_ok=True)

    from movix.app.runtime_decode_source import media_revision_identity
    from movix.media import (
        MediaLocationObservation,
        MediaUriKind,
        local_media_target,
        observe_media_target,
    )

    probe = probe_local_media(source, cadence_probe_mode=CadenceProbeMode.NONE)
    stream = _video_stream(probe)
    facts = proxy_facts_from_probe(probe)
    local_target = local_media_target(str(source.resolve()))
    observation = observe_media_target(
        "perf-asset",
        local_target,
        location=MediaLocationObservation(
            local_target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            local_target.resolved_location_key,
        ),
        cadence_probe_mode=CadenceProbeMode.NONE,
    )
    # The one revision identity the resolver, the filmstrip adapter and the
    # scheduler all key a proxy by.
    revision = media_revision_identity(observation.revision_signature)
    context = _policy_context(path=source, stream=stream, revision=revision)
    plan = plan_proxy_spec(
        context.coded_width,
        context.coded_height,
        rotation_degrees_cw=context.rotation_degrees_cw,
        pixel_aspect_ratio=context.pixel_aspect_ratio,
    )

    owner = ProxyMediaOwner(work_dir / "proxies")
    scheduler = ProxyGenerationScheduler(owner)
    policy = ProxyPolicyOwner(owner, scheduler)
    report: dict[str, object] = {
        "source": str(source),
        "source_bytes": source.stat().st_size,
        "coded_raster": [context.coded_width, context.coded_height],
        "declared_frame_rate": (
            None
            if context.declared_frame_rate is None
            else float(context.declared_frame_rate)
        ),
        "codec": context.codec,
        "bit_depth": context.bit_depth,
        "chroma_subsampling": context.chroma_subsampling,
        "proxy_output_raster": (
            None
            if plan.output_raster is None
            else [plan.output_raster.width, plan.output_raster.height]
        ),
    }
    decision = policy.note_source(context)
    report["decision"] = {
        "mode": decision.mode.value,
        "generate": decision.generate,
        "reasons": [reason.value for reason in decision.reasons],
        "unknowns": list(decision.unknowns),
        "policy_version": decision.policy_version,
        "pixels": decision.pixels,
        "spatial_load": (
            None
            if decision.spatial_load is None
            else float(decision.spatial_load)
        ),
        "throughput_load": (
            None
            if decision.throughput_load is None
            else float(decision.throughput_load)
        ),
    }
    print(json.dumps(report["decision"], indent=2))

    status = scheduler.status("perf-asset")
    started_generating = status.state in (
        ProxyWorkState.QUEUED,
        ProxyWorkState.GENERATING,
    )
    report["generation_started"] = started_generating
    if started_generating:
        started = time.perf_counter()
        status = _wait_for_terminal(scheduler, "perf-asset", args.timeout)
        report["generation_seconds"] = round(time.perf_counter() - started, 2)
    report["work_status"] = {
        "state": status.state.value,
        "failure": status.failure,
        "trigger": status.trigger,
        "proxy_revision": status.proxy_revision,
        "bytes": status.byte_size,
    }
    report["scheduler"] = scheduler.diagnostics()

    resolver = RuntimeDecodeSourceResolver(owner)
    request = _decode_request(
        path=source,
        stream=stream,
        facts=facts,
        revision=revision,
    )
    binding = resolver.bind(request)
    report["resolver"] = {
        "source_kind": binding.source_kind.value,
        "decision": binding.decision.value,
        "fallback_reason": (
            None
            if binding.fallback_reason is None
            else binding.fallback_reason.value
        ),
        "proxy_raster": list(binding.proxy_raster or ()),
        "generator_version": binding.generator_version,
        "proxy_revision": binding.proxy_revision,
    }
    report["resolver_diagnostics"] = resolver.diagnostics()
    if plan.spec is not None:
        record = owner.record(
            ProxyBinding(source, revision, plan.spec)
        )
        report["record_state"] = record.state.value
        report["record_failure"] = record.failure

    module = load_native_module()
    canvas = (1920, 1080)
    report["preview_original"] = _preview_measurements(
        module=module,
        path=source,
        kind="original",
        revision=1,
        fps=_frame_rate(stream),
        frames=args.frames,
        seeks=args.seeks,
        canvas=canvas,
    )
    if binding.is_proxy and binding.path is not None:
        report["preview_proxy"] = _preview_measurements(
            module=module,
            path=binding.path,
            kind="proxy",
            revision=1,
            fps=_frame_rate(stream),
            frames=args.frames,
            seeks=args.seeks,
            canvas=canvas,
        )
    if args.filmstrip:
        report["timeline_filmstrip"] = _filmstrip_evidence(
            source=source,
            observation=observation,
            owner=owner,
            work_dir=work_dir,
        )
    peak, current = _peak_working_set_bytes()
    snapshot = owner.snapshot()
    report["memory"] = {
        "peak_working_set_bytes": peak,
        "current_working_set_bytes": current,
        "proxy_cache_entries": snapshot.entries,
        "proxy_cache_bytes": snapshot.bytes_used,
    }

    report_path = work_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
