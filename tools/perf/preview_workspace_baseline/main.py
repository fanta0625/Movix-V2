"""Opt-in Windows Workspace Preview baseline for the real playback chain.

Run from the repository root, for example:

    python tools/perf/preview_workspace_baseline/main.py --scenario all

The tool drives the formal ``WorkspaceWindow`` composition, records bounded
monotonic stage/latency samples from the production owner boundaries, and
writes a JSON report under ``tests/.tmp/``. It is not Product or GUI
acceptance: offscreen runs and application-callback timing are not physical
present, sound, DPI or RHI evidence, and no threshold is encoded.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sys
from typing import Any, Callable


def _bootstrap() -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    source_root = repo_root / "src"
    tool_root = Path(__file__).resolve().parent
    for candidate in (str(source_root), str(tool_root)):
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
    return repo_root


REPO_ROOT = _bootstrap()

import av  # noqa: E402
from PySide6 import __version__ as pyside_version  # noqa: E402

from fixtures import (  # noqa: E402
    COMMITTED_MEDIA_ROOT,
    DEFAULT_WORKSPACE,
    LONG_GOP_FILENAME,
    build_hard_cut_project,
    build_single_source_project,
    ensure_long_gop_fixture,
    inspect_media,
    media_label,
    sha256_file,
)
from microbench import run_conversion_microbench  # noqa: E402
from resources import (  # noqa: E402
    ResourceSampler,
    default_audio_device,
    physical_present_measurement,
    probe_display,
    process_gpu_engine_instances,
)
from sampling import PreviewObservation  # noqa: E402
from scenarios import SCENARIO_METADATA  # noqa: E402
from workspace import WorkspacePreviewHarness  # noqa: E402

from movix.core import Time  # noqa: E402


_DEFAULT_OUTPUT = DEFAULT_WORKSPACE / "artifacts" / "latest.json"
_CUT = Time(3, 5)
_LONG_GOP_DURATION = Time.seconds(6)


def _default_play_actions(harness: WorkspacePreviewHarness) -> tuple:
    """The baseline always issues the real Program Play intent first."""

    return ((200, harness.click_play),)


def _scrub_actions(harness: WorkspacePreviewHarness) -> tuple:
    """Fast discrete seeks, then one continuous scrub, then pause/resume."""

    seeks = (1, 2, 3, 4, 5, 0.5, 4.5, 1.5, 5.5, 2.5)
    actions: list[tuple[int, Callable[[], None]]] = [
        (200, harness.click_play),
    ]
    offset = 600
    for seconds in seeks:
        target = Time(int(seconds * 1000), 1000)
        actions.append((offset, lambda target=target: harness.seek(target)))
        offset += 150
    actions.append((2_200, harness.start_scrub))
    offset = 2_260
    for seconds in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0):
        target = Time(int(seconds * 1000), 1000)
        actions.append((offset, lambda target=target: harness.update_scrub(target)))
        offset += 60
    actions.append((2_800, harness.release_scrub))
    actions.append((3_000, harness.click_pause))
    actions.append((3_200, harness.click_play))
    return tuple(actions)


@dataclass(frozen=True, slots=True)
class ScenarioSpec:
    name: str
    description: str
    project: Path
    run_ms: int
    build_actions: Callable[[WorkspacePreviewHarness], tuple] = (
        _default_play_actions
    )
    expectation: str = ""


@dataclass(slots=True)
class ScenarioResult:
    spec: ScenarioSpec
    repeat: int = 0
    stages: dict[str, Any] = field(default_factory=dict)
    latencies: dict[str, Any] = field(default_factory=dict)
    streams: dict[str, Any] = field(default_factory=dict)
    peaks: dict[str, float] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)
    notes: dict[str, Any] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)
    resources: dict[str, Any] = field(default_factory=dict)
    gpu: dict[str, Any] = field(default_factory=dict)
    ready_ms: float | None = None
    truncated: bool = False


def _spec(
    name: str,
    *,
    project: Path,
    run_ms: int,
    build_actions: Callable[[WorkspacePreviewHarness], tuple] = (
        _default_play_actions
    ),
) -> ScenarioSpec:
    """Pair a fixture/transport plan with its static scenario metadata."""

    description, expectation = SCENARIO_METADATA[name]
    return ScenarioSpec(
        name=name,
        description=description,
        project=project,
        run_ms=run_ms,
        build_actions=build_actions,
        expectation=expectation,
    )


def _scenario_specs(workspace_dir: Path) -> list[ScenarioSpec]:
    long_gop = ensure_long_gop_fixture(
        workspace_dir / "fixture" / LONG_GOP_FILENAME
    )
    copy_b = workspace_dir / "fixture" / "long_gop_copy.mp4"
    if not copy_b.is_file():
        copy_b.write_bytes(long_gop.read_bytes())
    single_project = build_single_source_project(
        project_path=workspace_dir / "projects" / "single_long_gop.movix.json",
        media_path=long_gop,
        duration=_LONG_GOP_DURATION,
    )
    hard_cut_project = build_hard_cut_project(
        project_path=workspace_dir / "projects" / "hard_cut_switch.movix.json",
        media_a=long_gop,
        media_b=copy_b,
        duration=_LONG_GOP_DURATION,
        cut=_CUT,
    )
    return [
        _spec("A_single_long_gop", project=single_project, run_ms=6_000),
        _spec(
            "B_hard_cut_source_switch",
            project=hard_cut_project,
            run_ms=1_600,
        ),
        _spec(
            "C_seek_scrub_pause_resume",
            project=single_project,
            run_ms=3_600,
            build_actions=_scrub_actions,
        ),
        _spec(
            "D_filmstrip_waveform_playback",
            project=(
                COMMITTED_MEDIA_ROOT / "av_sync_preview_project.movix.json"
            ),
            run_ms=3_000,
        ),
        _spec(
            "E_audio_only_lifecycle",
            project=COMMITTED_MEDIA_ROOT / "audio_only_project.movix.json",
            run_ms=2_000,
        ),
        _spec(
            "F_multi_audio_master",
            project=COMMITTED_MEDIA_ROOT / "multi_audio_project.movix.json",
            run_ms=4_000,
        ),
        _spec(
            "G_committed_two_file_hard_cut",
            project=(
                COMMITTED_MEDIA_ROOT / "preview_hard_cut_project.movix.json"
            ),
            run_ms=2_000,
        ),
    ]


def _run_scenario(
    spec: ScenarioSpec,
    *,
    offscreen: bool,
    repeat: int = 0,
    sample_resources: bool = True,
) -> ScenarioResult:
    observation = PreviewObservation()
    harness = WorkspacePreviewHarness(offscreen=offscreen)
    sampler = ResourceSampler(enabled=sample_resources)
    result = ScenarioResult(spec=spec, repeat=repeat)
    try:
        harness.begin_observation(observation)
        harness.open(spec.project)
        harness.attach_runtime_observation()
        sampler.start()
        try:
            harness.run_scenario(
                run_ms=spec.run_ms,
                actions=spec.build_actions(harness),
            )
        finally:
            counts = harness.end_observation_window()
            result.resources = sampler.stop()
        result.gpu = process_gpu_engine_instances()
        result.ready_ms = harness.ready_ms
        result.state = {
            "late_video_drop": counts.late_video_drop,
            "buffering_entries": counts.buffering_entries,
            "frame_to_loading": counts.frame_to_loading,
            "loading_to_frame": counts.loading_to_frame,
            "diagnostics": counts.diagnostics,
            "start_position": _fraction_text(counts.start_position),
            "end_position": _fraction_text(counts.end_position),
            "final_status": counts.final_status,
            "final_visual": counts.final_visual,
            "final_clock_kind": counts.final_clock_kind,
            "peak_buffered_video_frames": counts.peak_buffered_video_frames,
            "peak_prefetch_frames": counts.peak_prefetch_frames,
        }
        summary = observation.summary()
        result.stages = summary["stages"]
        result.latencies = summary["latencies"]
        result.streams = summary["streams"]
        result.peaks = summary["peaks"]
        result.counters = summary["counters"]
        result.notes = summary["notes"]
        result.truncated = summary["truncated"]
    finally:
        harness.close()
        observation.close()
    return result


def _fraction_text(value: Any) -> str | None:
    if value is None:
        return None
    fraction = value.to_fraction()
    return f"{fraction.numerator}/{fraction.denominator}"


def _runtime_environment() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "python": platform.python_version(),
        "pyside6": pyside_version,
        "pyav": av.__version__,
        "ffmpeg_libraries": {
            key: ".".join(str(part) for part in value)
            for key, value in av.library_versions.items()
        },
    }


def _safe_output(path: Path) -> Path:
    resolved = path.resolve()
    allowed = (
        (REPO_ROOT / "tests" / ".tmp").resolve(),
        (Path(__file__).resolve().parent / "artifacts").resolve(),
    )
    if not any(resolved.is_relative_to(root) for root in allowed):
        raise ValueError(
            "Report output must stay under tests/.tmp or the tool artifacts "
            "directory"
        )
    return resolved


def _summary_line(result: ScenarioResult) -> str:
    def p50(name: str) -> Any:
        entry = result.stages.get(name) or result.latencies.get(name)
        return None if not entry else entry.get("p50_ms")

    paint = result.streams.get("panel_paint") or {}
    return (
        f"{result.spec.name}[{result.repeat}]: "
        f"qimage_p50_ms={p50('qimage_convert')} "
        f"source_pixmap_p50_ms={p50('panel_source_pixmap')} "
        f"panel_scale_p50_ms={p50('panel_scale')} "
        f"submit_to_accept_p50_ms={p50('submit_to_accept')} "
        f"drop={result.state.get('late_video_drop')} "
        f"buffering={result.state.get('buffering_entries')} "
        f"panel_cleared_stable="
        f"{result.counters.get('panel_cleared_stable_frame', 0)} "
        f"panel_frames={result.counters.get('panel_frames_applied', 0)} "
        f"paint_p50_ms={paint.get('p50_ms')} "
        f"cpu_peak={result.resources.get('cpu_percent_peak')} "
        f"sessions={result.counters.get('sessions_opened')}"
    )


def _result_payload(result: ScenarioResult) -> dict[str, Any]:
    return {
        "name": result.spec.name,
        "repeat": result.repeat,
        "description": result.spec.description,
        "expectation": result.spec.expectation,
        "project": result.spec.project.relative_to(REPO_ROOT).as_posix(),
        "run_ms": result.spec.run_ms,
        "ready_ms": result.ready_ms,
        "truncated": result.truncated,
        "counters": result.counters,
        "stages": result.stages,
        "latencies": result.latencies,
        "streams": result.streams,
        "peaks": result.peaks,
        "resources": result.resources,
        "gpu": result.gpu,
        "state": result.state,
        "notes": result.notes,
    }


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _metric_aggregate(
    results: list[ScenarioResult],
    attribute: str,
) -> dict[str, Any]:
    aggregate: dict[str, Any] = {}
    keys: set[str] = set()
    for result in results:
        keys |= set(getattr(result, attribute).keys())
    for key in sorted(keys):
        entries = [
            getattr(result, attribute).get(key, {}) for result in results
        ]
        p50 = [entry.get("p50_ms") for entry in entries]
        p95 = [entry.get("p95_ms") for entry in entries]
        maximum = [entry.get("max_ms") for entry in entries]
        aggregate[key] = {
            "repeats": len(results),
            "p50_ms_each": p50,
            "p50_ms_median": _median([v for v in p50 if v is not None]),
            "p95_ms_each": p95,
            "p95_ms_median": _median([v for v in p95 if v is not None]),
            "max_ms_each": maximum,
            "max_ms_max": max(
                (v for v in maximum if v is not None), default=None
            ),
        }
    return aggregate


def _aggregate(results: list[ScenarioResult]) -> dict[str, Any]:
    by_name: dict[str, list[ScenarioResult]] = {}
    for result in results:
        by_name.setdefault(result.spec.name, []).append(result)
    aggregate: dict[str, Any] = {}
    for name, group in by_name.items():
        aggregate[name] = {
            "repeats": len(group),
            "stages": _metric_aggregate(group, "stages"),
            "latencies": _metric_aggregate(group, "latencies"),
            "late_video_drop_each": [
                result.state.get("late_video_drop") for result in group
            ],
            "buffering_entries_each": [
                result.state.get("buffering_entries") for result in group
            ],
            "frame_to_loading_each": [
                result.state.get("frame_to_loading") for result in group
            ],
            "cpu_percent_peak_each": [
                result.resources.get("cpu_percent_peak") for result in group
            ],
            "rss_peak_bytes_each": [
                result.resources.get("rss_peak_bytes") for result in group
            ],
            "gpu_engine_instances_each": [
                result.gpu.get("instances") for result in group
            ],
        }
    return aggregate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario",
        default="all",
        help="comma-separated scenario names or 'all'",
    )
    parser.add_argument("--output", type=Path, default=_DEFAULT_OUTPUT)
    parser.add_argument(
        "--native",
        action="store_true",
        help="use a native window instead of the offscreen platform",
    )
    parser.add_argument(
        "--repeats",
        type=int,
        default=1,
        help="run the selected scenarios this many times (>=1)",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=DEFAULT_WORKSPACE,
        help="task-local directory for generated fixtures and projects",
    )
    parser.add_argument(
        "--no-prewarm",
        action="store_true",
        help=(
            "disable the cross-source cut prewarm for a same-build A/B "
            "comparison of the hard-cut neighborhood"
        ),
    )
    parser.add_argument(
        "--no-microbench",
        action="store_true",
        help="skip the isolated RGB24 -> QImage -> pixmap microbenchmark",
    )
    parser.add_argument(
        "--no-resource-sampling",
        action="store_true",
        help="disable process CPU/RSS/thread sampling during playback",
    )
    args = parser.parse_args()

    if sys.platform != "win32":
        parser.error("This baseline currently validates Windows only")
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")

    output = _safe_output(args.output)
    workspace_dir = args.workspace.resolve()
    specs = _scenario_specs(workspace_dir)
    if args.scenario != "all":
        requested = {name.strip() for name in args.scenario.split(",")}
        selected = [spec for spec in specs if spec.name in requested]
        missing = requested - {spec.name for spec in selected}
        if missing:
            parser.error(f"Unknown scenario(s): {', '.join(sorted(missing))}")
        specs = selected

    results: list[ScenarioResult] = []
    import movix.app.av_preview as _av_preview

    original_prewarm = _av_preview.AVPreviewCoordinator._sync_video_cut_prewarm
    if args.no_prewarm:
        _av_preview.AVPreviewCoordinator._sync_video_cut_prewarm = (
            lambda self: None
        )
    try:
        for repeat in range(args.repeats):
            for spec in specs:
                print(f"running {spec.name} repeat={repeat} ...")
                result = _run_scenario(
                    spec,
                    offscreen=not args.native,
                    repeat=repeat,
                    sample_resources=not args.no_resource_sampling,
                )
                results.append(result)
                print("  " + _summary_line(result))
    finally:
        _av_preview.AVPreviewCoordinator._sync_video_cut_prewarm = (
            original_prewarm
        )

    display = probe_display()
    microbench = None
    if not args.no_microbench:
        target_width = max(
            (
                int(result.peaks.get("panel_target_physical_width", 0))
                for result in results
            ),
            default=0,
        ) or 1280
        target_height = max(
            (
                int(result.peaks.get("panel_target_physical_height", 0))
                for result in results
            ),
            default=0,
        ) or 720
        microbench = run_conversion_microbench(
            offscreen=not args.native,
            target_width=target_width,
            target_height=target_height,
            device_pixel_ratio=1.0,
        )
        microbench["target_source"] = (
            "max observed panel physical target across scenarios"
        )
    long_gop = ensure_long_gop_fixture(
        workspace_dir / "fixture" / LONG_GOP_FILENAME
    )
    hard_cut_v1 = COMMITTED_MEDIA_ROOT / "preview_25fps.mp4"
    hard_cut_v2 = COMMITTED_MEDIA_ROOT / "video_only.mp4"
    multi_audio = COMMITTED_MEDIA_ROOT / "multi_audio_project.movix.json"
    report = {
        "status": "OBSERVATION",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": (
            "formal Workspace Preview chain: queue/latest-wins, source "
            "open/seek/decode/pixel conversion, worker-to-Qt accept, app "
            "drop/rebuffer/underrun, hard-cut session switch"
        ),
        "not_product_acceptance": True,
        "offscreen": not args.native,
        "environment": {
            **_runtime_environment(),
            "display": display,
            "audio_output_default": default_audio_device(),
        },
        "present_measurement": {
            "physical_present_interval": physical_present_measurement(),
            "panel_paint_cadence": {
                "measured": True,
                "boundary": (
                    "Qt QWidget paint events on the real native window; "
                    "application-level cadence, not physical scanout"
                ),
            },
        },
        "microbench": microbench,
        "fixtures": {
            "long_gop": inspect_media(long_gop),
            "av_sync_preview": inspect_media(
                COMMITTED_MEDIA_ROOT / "av_sync_preview.mp4"
            ),
            "hard_cut_v1": inspect_media(hard_cut_v1),
            "hard_cut_v2": inspect_media(hard_cut_v2),
            "multi_audio_project": {
                "path": media_label(multi_audio),
                "sha256": sha256_file(multi_audio),
                "bytes": multi_audio.stat().st_size,
            },
        },
        "configuration": {
            "scenarios": [spec.name for spec in specs],
            "repeats": args.repeats,
            "run_ms": {spec.name: spec.run_ms for spec in specs},
            "cut_seconds": "3/5",
            "cut_prewarm_enabled": not args.no_prewarm,
            "resource_sampling_enabled": not args.no_resource_sampling,
            "sampling_default_off_in_product": True,
            "tool_timer_only_paces_intents": True,
            "os_cache_cold_not_claimed": True,
        },
        "coverage": {
            "measured": [
                "qimage_convert",
                "panel_source_pixmap",
                "panel_scale",
                "panel_apply_frame",
                "panel_paint_cadence",
                "accept_to_panel",
                "submit_to_accept",
                "submit_to_panel",
                "play_start_to_first_frame",
                "loading_gap",
                "video_request_replaced",
                "stale_delivery_rejected",
                "video_prefetches",
                "video_prewarms",
                "prewarm_promotions",
                "speculative_yields",
                "app_late_video_drop",
                "buffering_entries",
                "diagnostic_audio_output_underrun",
                *(
                    [] if args.no_resource_sampling else [
                        "process_cpu_peak",
                        "process_rss_peak",
                        "process_threads_peak",
                    ]
                ),
                "gpu_engine_instance_query",
                "isolated_rgb24_to_qimage_microbench",
            ],
            "not_measured": [
                *(
                    ["process_cpu_peak", "process_rss_peak", "process_threads_peak"]
                    if args.no_resource_sampling else []
                ),
                "session_open",
                "session_seek",
                "decode_at",
                "prefetch_decode",
                "rgb_convert_inside_rust",
                "submit_to_worker_start",
                "worker_start_to_decode_done",
                "decode_done_to_accept",
                "decode_cancelled",
                "gpu_upload",
                "gpu_percent_peak",
                "physical_present_interval",
                "physical_frame_pacing",
                "audio_device_physical_latency",
                "audio_underrun_wallclock",
                "sound",
                "dpi_rhi_backend",
                "filmstrip_waveform_worker_activity",
            ],
        },
        "aggregates": _aggregate(results),
        "scenarios": [_result_payload(result) for result in results],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"report={output.relative_to(REPO_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
