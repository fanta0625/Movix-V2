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
)
from sampling import PreviewObservation  # noqa: E402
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
    stages: dict[str, Any] = field(default_factory=dict)
    latencies: dict[str, Any] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)
    notes: dict[str, Any] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)
    ready_ms: float | None = None
    truncated: bool = False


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
        ScenarioSpec(
            name="A_single_long_gop",
            description="Continuous 1080p Long-GOP single-source playback",
            project=single_project,
            run_ms=6_000,
            expectation="one session, no seek; per-frame drop and latency",
        ),
        ScenarioSpec(
            name="B_hard_cut_source_switch",
            description="Adjacent clips backed by two physical sources",
            project=hard_cut_project,
            run_ms=1_600,
            expectation="two sessions; session-open cost at the 0.6s cut",
        ),
        ScenarioSpec(
            name="C_seek_scrub_pause_resume",
            description="Fast seek burst, continuous scrub, pause/resume",
            project=single_project,
            run_ms=3_600,
            build_actions=_scrub_actions,
            expectation="generation discontinuity, cancel, latest-wins",
        ),
        ScenarioSpec(
            name="D_filmstrip_waveform_playback",
            description="Audio+video fixture playback with Timeline visible",
            project=COMMITTED_MEDIA_ROOT / "av_sync_preview_project.movix.json",
            run_ms=3_000,
            expectation=(
                "audio-master playback; filmstrip/waveform activity is not "
                "directly observable offscreen"
            ),
        ),
        ScenarioSpec(
            name="E_audio_only_lifecycle",
            description="Audio-only Program playback lifecycle validation",
            project=COMMITTED_MEDIA_ROOT / "audio_only_project.movix.json",
            run_ms=2_000,
            expectation="audio-only attribution: no video session",
        ),
    ]


def _run_scenario(spec: ScenarioSpec, *, offscreen: bool) -> ScenarioResult:
    observation = PreviewObservation()
    harness = WorkspacePreviewHarness(offscreen=offscreen)
    result = ScenarioResult(spec=spec)
    try:
        harness.begin_observation(observation)
        harness.open(spec.project)
        harness.attach_runtime_observation()
        try:
            harness.run_scenario(
                run_ms=spec.run_ms,
                actions=spec.build_actions(harness),
            )
        finally:
            counts = harness.end_observation_window()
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
            "peak_buffered_video_frames": counts.peak_buffered_video_frames,
            "peak_prefetch_frames": counts.peak_prefetch_frames,
        }
        summary = observation.summary()
        result.stages = summary["stages"]
        result.latencies = summary["latencies"]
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

    return (
        f"{result.spec.name}: "
        f"qimage_p50_ms={p50('qimage_convert')} "
        f"submit_to_accept_p50_ms={p50('submit_to_accept')} "
        f"drop={result.state.get('late_video_drop')} "
        f"buffering={result.state.get('buffering_entries')} "
        f"sessions={result.counters.get('sessions_opened')}"
    )


def _result_payload(result: ScenarioResult) -> dict[str, Any]:
    return {
        "name": result.spec.name,
        "description": result.spec.description,
        "expectation": result.spec.expectation,
        "project": result.spec.project.relative_to(REPO_ROOT).as_posix(),
        "run_ms": result.spec.run_ms,
        "ready_ms": result.ready_ms,
        "truncated": result.truncated,
        "counters": result.counters,
        "stages": result.stages,
        "latencies": result.latencies,
        "state": result.state,
        "notes": result.notes,
    }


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
    args = parser.parse_args()

    if sys.platform != "win32":
        parser.error("This baseline currently validates Windows only")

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
        for spec in specs:
            print(f"running {spec.name} ...")
            result = _run_scenario(spec, offscreen=not args.native)
            results.append(result)
            print("  " + _summary_line(result))
    finally:
        _av_preview.AVPreviewCoordinator._sync_video_cut_prewarm = (
            original_prewarm
        )

    long_gop = ensure_long_gop_fixture(
        workspace_dir / "fixture" / LONG_GOP_FILENAME
    )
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
        "environment": _runtime_environment(),
        "fixtures": {
            "long_gop": inspect_media(long_gop),
            "av_sync_preview": inspect_media(
                COMMITTED_MEDIA_ROOT / "av_sync_preview.mp4"
            ),
        },
        "configuration": {
            "scenarios": [spec.name for spec in specs],
            "run_ms": {spec.name: spec.run_ms for spec in specs},
            "cut_seconds": "3/5",
            "cut_prewarm_enabled": not args.no_prewarm,
            "sampling_default_off_in_product": True,
            "tool_timer_only_paces_intents": True,
            "os_cache_cold_not_claimed": True,
        },
        "coverage": {
            "measured": [
                "qimage_convert",
                "display_transform",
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
                "diagnostic_hard_video_rebuffer",
                "diagnostic_audio_output_underrun",
            ],
            "not_measured": [
                "session_open",
                "session_seek",
                "decode_at",
                "prefetch_decode",
                "rgb_convert",
                "submit_to_worker_start",
                "worker_start_to_decode_done",
                "decode_done_to_accept",
                "decode_cancelled",
                "gpu_upload",
                "physical_present_interval",
                "physical_frame_pacing",
                "audio_device_physical_latency",
                "sound",
                "dpi_rhi_backend",
                "filmstrip_waveform_worker_activity",
            ],
        },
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
