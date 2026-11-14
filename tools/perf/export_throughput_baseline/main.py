"""Opt-in evidence for the real Export render path on real Project media.

This harness opens one real Project through the production Workspace reader,
builds the real delivery planning chain for one Program range (FULL or an
explicit time range), and runs the real PyAV backend into a task-local target.
It reports the wall time of every export phase, the sustained frame rate, and
the same run's output size and validation, so two runs of the same machine and
material can be compared without guessing.

Design notes:

* the range is planned with the delivery chain the Export panel uses
  (``build_export_plan`` + ``resolve_encoding_spec`` with the product profile
  family and provider variant), so the measured render is the shipped render;
* the target must not exist and is never a user file: the tool refuses to
  overwrite anything and writes only under the path it is given;
* it is a diagnostic, not a product path: nothing in ``src/`` imports it, no
  threshold is encoded and it must not be added to default pytest.

Example (Windows, repository root)::

    python tools/perf/export_throughput_baseline/main.py \
        --project "C:\\Users\\me\\Videos\\clip.movix" --seconds 20

The default report path is
``tests/.tmp/export-throughput-baseline/report.json``: disposable task data.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
try:  # A caller may pin another checkout (a HEAD snapshot) through PYTHONPATH.
    import movix  # noqa: F401
except ModuleNotFoundError:  # pragma: no cover - normal repository run
    sys.path.insert(0, str(REPO_ROOT / "src"))

DEFAULT_PROJECT = Path(r"C:\Users\xin\Videos\测试.movix")
DEFAULT_REPORT = (
    REPO_ROOT / "tests" / ".tmp" / "export-throughput-baseline" / "report.json"
)


def _load_project(path: Path) -> Any:
    from movix.app import OpenWorkspaceProjectRequest, Workspace

    workspace = Workspace()
    result = workspace.open_project(
        OpenWorkspaceProjectRequest(path, workspace.observe().workspace_revision)
    )
    assert result.status.value == "committed", result
    state = workspace.observe()
    tab = state.tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    return workspace, session.observe().project


def measure(
    project_path: Path,
    *,
    seconds: float | None,
    target: Path,
) -> dict[str, Any]:
    from movix.core import (
        Time,
        TimeRange,
        create_project_semantic_snapshot,
    )
    from movix.export import (
        LIBX264_REFERENCE_V1,
        STANDARD_H264_SDR_V2,
        ExportBackendRequest,
        ExportPhase,
        ExportPresetId,
        build_export_plan,
        export_with_pyav,
        observe_local_file,
        resolve_encoding_spec,
    )
    from movix.program import (
        ProgramEvaluationSuccess,
        ProgramInputCorrelation,
        ProgramRangeRequest,
        evaluate_full_program,
        evaluate_program_range,
    )

    if target.exists():
        raise SystemExit(f"refusing to overwrite an existing file: {target}")

    workspace, project = _load_project(project_path)
    rate = project.sequence.program_settings.edit_rate
    correlation = ProgramInputCorrelation(
        "session-export-baseline",
        project.id,
        project.sequence.id,
        project.timeline.id,
        0,
        create_project_semantic_snapshot(project),
    )
    timings: dict[str, float] = {}
    if seconds is None:
        started = time.perf_counter()
        program = evaluate_full_program(project, correlation=correlation)
        requested = None
    else:
        frames = int(
            seconds
            * (rate.numerator / rate.denominator)
            // 1
        )
        requested = TimeRange(Time.zero(), Time.frames(frames, rate))
        started = time.perf_counter()
        program = evaluate_program_range(
            project,
            correlation=correlation,
            request=ProgramRangeRequest(requested.start, requested.duration),
        )
    assert isinstance(program, ProgramEvaluationSuccess), program
    timings["program_s"] = time.perf_counter() - started

    started = time.perf_counter()
    plan = build_export_plan(
        program,
        ExportPresetId.PORTRAIT_1080P_V0_1
        if project.sequence.program_settings.canvas.height_pixels
        > project.sequence.program_settings.canvas.width_pixels
        else ExportPresetId.LANDSCAPE_1080P_V0_1,
        timeline_range=requested,
    )
    timings["plan_s"] = time.perf_counter() - started
    started = time.perf_counter()
    spec = resolve_encoding_spec(
        plan, STANDARD_H264_SDR_V2, LIBX264_REFERENCE_V1
    )
    timings["spec_s"] = time.perf_counter() - started

    request = ExportBackendRequest(
        job_id="export-throughput-baseline",
        plan=plan,
        spec=spec,
        target_path=str(target),
        target_observation=observe_local_file(target),
    )
    phases: list[list[Any]] = []
    progress: list[list[float]] = []
    started = time.perf_counter()

    def on_phase(phase: ExportPhase) -> None:
        phases.append([phase.value, round(time.perf_counter() - started, 4)])

    def on_progress(frames: int, audio_samples: int) -> None:
        progress.append(
            [
                round(time.perf_counter() - started, 4),
                frames,
                audio_samples,
            ]
        )

    receipt = export_with_pyav(
        request, phase_changed=on_phase, progress=on_progress
    )
    total = time.perf_counter() - started
    phase_spans: dict[str, float] = {}
    for index, (name, at) in enumerate(phases):
        next_at = phases[index + 1][1] if index + 1 < len(phases) else total
        phase_spans[name] = round(next_at - at, 4)
    return {
        "project": str(project_path),
        "target": str(target),
        "range_seconds": seconds,
        "frame_count": plan.video_frame_count,
        "audio_frame_count": plan.audio_frame_count,
        "spec": {
            "width": spec.width,
            "height": spec.height,
            "frame_rate": str(spec.frame_rate),
            "provider": spec.provider_id,
            "profile_family": spec.profile_family.value,
            "profile_revision": spec.profile_revision,
        },
        "planning_seconds": {
            name: round(value, 4) for name, value in timings.items()
        },
        "phase_marks": phases,
        "phase_seconds": phase_spans,
        "total_seconds": round(total, 4),
        "frames_per_second": round(plan.video_frame_count / total, 3),
        "realtime_ratio": round(
            (
                total
                / (
                    plan.video_frame_count
                    * (
                        spec.frame_rate.denominator
                        / spec.frame_rate.numerator
                    )
                )
            ),
            4,
        ),
        "output_bytes": receipt.output_size_bytes,
        "validation": {
            "container": receipt.validation.container,
            "video_codec": receipt.validation.video_codec,
            "audio_codec": receipt.validation.audio_codec,
            "width": receipt.validation.width,
            "height": receipt.validation.height,
            "decoded_video_frames": receipt.validation.decoded_video_frame_count,
            "expected_video_frames": receipt.validation.expected_video_frame_count,
            "pts_strictly_increasing": (
                receipt.validation.video_pts_strictly_increasing
            ),
            "color_primaries": receipt.validation.color_primaries,
            "color_range": receipt.validation.color_range,
            "sample_aspect_ratio": str(receipt.validation.sample_aspect_ratio),
            "faststart": receipt.validation.faststart,
        },
        "progress_samples": len(progress),
        "progress_head": progress[:3],
        "progress_tail": progress[-3:],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=DEFAULT_PROJECT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--seconds",
        type=float,
        default=None,
        help="explicit range length from 0; omit for the whole Sequence",
    )
    parser.add_argument(
        "--label",
        default="",
        help="short label recorded in the report (for example before/after)",
    )
    parser.add_argument(
        "--work",
        type=Path,
        default=REPO_ROOT / "tests" / ".tmp" / "export-throughput-baseline",
        help="task-local directory for the disposable output file",
    )
    arguments = parser.parse_args()

    arguments.work.mkdir(parents=True, exist_ok=True)
    suffix = "full" if arguments.seconds is None else f"{arguments.seconds:g}s"
    target = arguments.work / f"export-{arguments.label or 'run'}-{suffix}.mp4"
    report = measure(
        arguments.project, seconds=arguments.seconds, target=target
    )
    report["label"] = arguments.label
    arguments.report.parent.mkdir(parents=True, exist_ok=True)
    arguments.report.write_text(
        json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                key: report[key]
                for key in (
                    "frame_count",
                    "phase_seconds",
                    "total_seconds",
                    "frames_per_second",
                    "realtime_ratio",
                    "output_bytes",
                )
            },
            indent=1,
        )
    )
    print(f"report: {arguments.report}")


if __name__ == "__main__":
    main()
