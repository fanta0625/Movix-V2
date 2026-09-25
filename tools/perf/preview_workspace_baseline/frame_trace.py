"""Opt-in per-frame attribution trace of the Program Preview drop policy.

This is an analysis-only extension of the Workspace Preview baseline. It wraps
the *existing* app-owner decision points (``_sync_visual``,
``_select_video_frame``, ``accept_video_frame`` and ``_issue_video_request``)
and records, for every selection/delivery, the exact program position, demand
time, buffered frame times and resulting visual state. It changes no product
state, schedules no work and is never imported by ``src/``.

The purpose is attribution, not scoring: it separates

* a frame that was already being displayed and only *aged* past the soft
  tolerance while its successor was still in flight (state-policy drop), from
* a freshly delivered frame that was genuinely too old to present
  (transport/late drop), from
* a demand whose frame never became available before the hard threshold
  (explicit rebuffer).

Run from the repository root on Windows::

    python tools/perf/preview_workspace_baseline/frame_trace.py \\
        --scenario A_single_long_gop --repeats 3
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from time import perf_counter_ns
from typing import Any


def _bootstrap() -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    source_root = repo_root / "src"
    tool_root = Path(__file__).resolve().parent
    for candidate in (str(source_root), str(tool_root)):
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
    return repo_root


REPO_ROOT = _bootstrap()

from fixtures import (  # noqa: E402
    DEFAULT_WORKSPACE,
    LONG_GOP_FILENAME,
    build_hard_cut_project,
    build_single_source_project,
    ensure_long_gop_fixture,
)
from sampling import PreviewObservation  # noqa: E402

from movix.core import Time  # noqa: E402


_CUT = Time(3, 5)
_LONG_GOP_DURATION = Time.seconds(6)
_TRACE_BOUND = 20_000


def _fraction(value: Any) -> str | None:
    if value is None:
        return None
    fraction = value.to_fraction()
    return f"{fraction.numerator}/{fraction.denominator}"


def _frame_id(frame: Any) -> str | None:
    if frame is None:
        return None
    return f"{frame.clip_id}@{_fraction(frame.presentation_time)}"


@dataclass(slots=True)
class FrameTrace:
    """Bounded, analysis-only record of drop-policy decisions."""

    events: list[dict[str, Any]] = field(default_factory=list)
    truncated: bool = False
    trigger: str = "unknown"

    def record(self, event: dict[str, Any]) -> None:
        if len(self.events) < _TRACE_BOUND:
            self.events.append(event)
        else:
            self.truncated = True


class FrameTraceProbe:
    """Wrap the existing coordinator decision points for attribution only."""

    def __init__(self, trace: FrameTrace) -> None:
        self._trace = trace
        self._originals: dict[str, Any] = {}
        self._trigger = "unknown"

    def install(self) -> None:
        from movix.app import av_preview as _av_preview

        coordinator = _av_preview.AVPreviewCoordinator
        self._originals = {
            "_sync_visual": coordinator._sync_visual,
            "_select_video_frame": coordinator._select_video_frame,
            "accept_video_frame": coordinator.accept_video_frame,
            "_issue_video_request": coordinator._issue_video_request,
            "pump": coordinator.pump,
        }
        probe = self

        def pump(instance: Any) -> Any:
            probe._trigger = "pump"
            return probe._originals["pump"](instance)

        def sync_visual(instance: Any) -> Any:
            probe._trigger = "sync_visual"
            return probe._originals["_sync_visual"](instance)

        def accept_video_frame(instance: Any, frame: Any) -> Any:
            probe._trigger = "accept_video_frame"
            return probe._originals["accept_video_frame"](instance, frame)

        def issue_video_request(instance: Any, request: Any) -> Any:
            before = instance._video_request_pending
            result = probe._originals["_issue_video_request"](instance, request)
            after = instance._video_request_pending
            if request is not None and after != before:
                probe._trace.record(
                    {
                        "event": "issue_request",
                        "t_ns": perf_counter_ns(),
                        "trigger": probe._trigger,
                        "position": _fraction(instance.state.position),
                        "request": (
                            f"{request.clip_id}@{_fraction(request.timeline_time)}"
                        ),
                    }
                )
            return result

        def select_video_frame(instance: Any) -> Any:
            state = instance.state
            request = state.video_request
            before_frame = state.frame
            before_visual = state.visual_status.value
            before_dropped = state.dropped_video_frames
            before_buffer = [
                _frame_id(frame) for frame in instance._video_frames
            ]
            pending = instance._video_request_pending
            candidate = None
            if request is not None:
                eligible = [
                    frame
                    for frame in instance._video_frames
                    if frame.generation == state.generation
                    and frame.clip_id == request.clip_id
                    and frame.presentation_time <= state.position
                ]
                if eligible:
                    candidate = max(
                        eligible,
                        key=lambda value: value.presentation_time.to_fraction(),
                    )
            result = probe._originals["_select_video_frame"](instance)
            after = instance.state
            dropped_delta = after.dropped_video_frames - before_dropped
            changed = (
                dropped_delta
                or after.visual_status.value != before_visual
                or after.frame is not before_frame
            )
            if not changed:
                return result
            probe._trace.record(
                {
                    "event": "select",
                    "t_ns": perf_counter_ns(),
                    "trigger": probe._trigger,
                    "position": _fraction(state.position),
                    "video_time": _fraction(state.video_time),
                    "request": (
                        None
                        if request is None
                        else f"{request.clip_id}@{_fraction(request.timeline_time)}"
                    ),
                    "buffer_before": before_buffer,
                    "displayed_before": _frame_id(before_frame),
                    "pending": (
                        None
                        if pending is None
                        else f"{pending.clip_id}@{_fraction(pending.timeline_time)}"
                    ),
                    "visual_before": before_visual,
                    "visual_after": after.visual_status.value,
                    "displayed_after": _frame_id(after.frame),
                    "dropped_delta": dropped_delta,
                    "candidate": _frame_id(candidate),
                }
            )
            return result

        patches = {
            "pump": pump,
            "_sync_visual": sync_visual,
            "accept_video_frame": accept_video_frame,
            "_issue_video_request": issue_video_request,
            "_select_video_frame": select_video_frame,
        }
        for name, replacement in patches.items():
            setattr(coordinator, name, replacement)

    def uninstall(self) -> None:
        from movix.app import av_preview as _av_preview

        coordinator = _av_preview.AVPreviewCoordinator
        for name, original in self._originals.items():
            setattr(coordinator, name, original)

    def __enter__(self) -> "FrameTraceProbe":
        self.install()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.uninstall()


def _classify(trace: FrameTrace) -> dict[str, int]:
    """Summarize each drop by whether the dropped frame was already shown."""

    summary = {
        "drops_total": 0,
        "drop_of_displayed_frame": 0,
        "drop_of_newer_candidate": 0,
        "drop_of_older_candidate": 0,
        "loading_from_no_eligible": 0,
        "wrong_side_displayed": 0,
    }
    for event in trace.events:
        if event["event"] != "select":
            continue
        request = event["request"]
        shown = event["displayed_after"]
        if request is not None and shown is not None:
            if _clip_of(request) != _clip_of(shown):
                summary["wrong_side_displayed"] += 1
        if event["dropped_delta"]:
            summary["drops_total"] += event["dropped_delta"]
            candidate = event["candidate"]
            displayed = event["displayed_before"]
            if candidate is None:
                continue
            candidate_time = candidate.split("@")[1]
            if candidate == displayed:
                summary["drop_of_displayed_frame"] += 1
            elif displayed is not None:
                displayed_time = displayed.split("@")[1]
                if _fraction_greater(candidate_time, displayed_time):
                    summary["drop_of_newer_candidate"] += 1
                else:
                    summary["drop_of_older_candidate"] += 1
        if (
            event["visual_after"] == "loading"
            and event["displayed_before"] is None
            and not event["dropped_delta"]
        ):
            summary["loading_from_no_eligible"] += 1
    return summary


def _fraction_greater(left: str, right: str) -> bool:
    ln, ld = (int(part) for part in left.split("/"))
    rn, rd = (int(part) for part in right.split("/"))
    return ln * rd > rn * ld


def _clip_of(identity: str) -> str:
    return identity.split("@")[0]


def _scenario_projects(workspace_dir: Path) -> dict[str, Path]:
    long_gop = ensure_long_gop_fixture(
        workspace_dir / "fixture" / LONG_GOP_FILENAME
    )
    copy_b = workspace_dir / "fixture" / "long_gop_copy.mp4"
    if not copy_b.is_file():
        copy_b.write_bytes(long_gop.read_bytes())
    return {
        "A_single_long_gop": build_single_source_project(
            project_path=workspace_dir / "projects" / "single_long_gop.movix.json",
            media_path=long_gop,
            duration=_LONG_GOP_DURATION,
        ),
        "B_hard_cut_source_switch": build_hard_cut_project(
            project_path=workspace_dir / "projects" / "hard_cut_switch.movix.json",
            media_a=long_gop,
            media_b=copy_b,
            duration=_LONG_GOP_DURATION,
            cut=_CUT,
        ),
    }


def _run_once(
    *,
    name: str,
    project: Path,
    run_ms: int,
    offscreen: bool,
) -> dict[str, Any]:
    from workspace import WorkspacePreviewHarness

    trace = FrameTrace()
    harness = WorkspacePreviewHarness(offscreen=offscreen)
    try:
        harness.begin_observation(PreviewObservation())
        harness.open(project)
        harness.attach_runtime_observation()
        with FrameTraceProbe(trace):
            harness.run_scenario(
                run_ms=run_ms,
                actions=((200, harness.click_play),),
            )
    finally:
        harness.end_observation_window()
        harness.close()
    return {
        "scenario": name,
        "events": trace.events,
        "truncated": trace.truncated,
        "classification": _classify(trace),
    }


def _safe_output(path: Path) -> Path:
    resolved = path.resolve()
    allowed = (
        (REPO_ROOT / "tests" / ".tmp").resolve(),
        (Path(__file__).resolve().parent / "artifacts").resolve(),
    )
    if not any(resolved.is_relative_to(root) for root in allowed):
        raise ValueError(
            "Trace output must stay under tests/.tmp or the tool artifacts "
            "directory"
        )
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario",
        default="A_single_long_gop",
        help="A_single_long_gop or B_hard_cut_source_switch",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("tests/.tmp/preview-frame-trace/latest.json"),
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=DEFAULT_WORKSPACE,
        help="task-local directory for generated fixtures and projects",
    )
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("This trace currently validates Windows only")
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")

    output = _safe_output(args.output)
    workspace_dir = args.workspace.resolve()
    projects = _scenario_projects(workspace_dir)
    if args.scenario not in projects:
        parser.error(f"Unknown scenario: {args.scenario}")
    run_ms = 6_000 if args.scenario == "A_single_long_gop" else 1_600

    runs = [
        _run_once(
            name=args.scenario,
            project=projects[args.scenario],
            run_ms=run_ms,
            offscreen=not args.native,
        )
        for _ in range(args.repeats)
    ]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "created_at_utc": datetime.now(timezone.utc).isoformat(),
                "offscreen": not args.native,
                "scope": "analysis-only; not product or physical evidence",
                "runs": runs,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    for run in runs:
        print(f"{run['scenario']}: {json.dumps(run['classification'])}")
    print(f"trace={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
