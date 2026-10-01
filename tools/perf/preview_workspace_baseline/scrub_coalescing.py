"""Opt-in attribution for high-frequency Timeline scrub coalescing.

Companion to the Workspace Preview baseline. It drives the real Workspace
Program Preview runtime through the production scrub entry points
(``start_scrub``/``update_scrub``/``release_scrub``) with a fast forward and
reverse sweep, and reports how many pointer intents became how many
authoritative seeks, generations, cancels, accepted deliveries and applied
panel frames.

It is analysis-only: nothing in ``src/`` imports it, it never changes product
behavior, and it is not part of default pytest. Offscreen runs are not physical
GUI evidence. The before/after reference is the bounded coalescing change in
``movix.ui.qt._workspace_preview``; Rust-internal session/decode/seek timings
remain ``NOT-MEASURED`` here and are only visible through the shared baseline's
owner-boundary stages.

Run from the repository root, on Windows::

    python tools/perf/preview_workspace_baseline/scrub_coalescing.py --repeats 3
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import sys
from typing import Any, Callable


def _bootstrap() -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    tool_root = Path(__file__).resolve().parent
    for candidate in (str(repo_root / "src"), str(tool_root)):
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
    return repo_root


REPO_ROOT = _bootstrap()

from fixtures import (  # noqa: E402
    DEFAULT_WORKSPACE,
    LONG_GOP_FILENAME,
    build_single_source_project,
    ensure_long_gop_fixture,
)
from sampling import PreviewObservation  # noqa: E402
from workspace import WorkspacePreviewHarness  # noqa: E402

from movix.core import Time  # noqa: E402


@dataclass(slots=True)
class ScrubProbe:
    """Owner-boundary counters captured during one scrub burst."""

    intents: int = 0
    seeks: int = 0
    generations: set[int] = field(default_factory=set)
    cancels: int = 0

    def summary(self) -> dict[str, int]:
        return {
            "scrub_intents": self.intents,
            "coordinator_seeks": self.seeks,
            "distinct_generations": len(self.generations),
            "worker_cancels": self.cancels,
        }


def _sweep_targets(updates: int, duration_seconds: int = 6) -> list[Time]:
    """A forward then reverse sweep of exact rational scrub targets."""

    if updates < 2 or duration_seconds <= 0:
        raise ValueError("updates must be >= 2 and duration must be positive")
    forward = [
        Time(duration_seconds * index, updates)
        for index in range(1, updates + 1)
    ]
    reverse = list(reversed(forward[:-1]))
    return forward + reverse


def _run_once(
    workspace_dir: Path,
    *,
    updates: int,
    interval_ms: int,
    native: bool,
    no_coalesce: bool,
    repeat: int,
) -> dict[str, Any]:
    long_gop = ensure_long_gop_fixture(workspace_dir / "fixture" / LONG_GOP_FILENAME)
    project = build_single_source_project(
        project_path=workspace_dir / "projects" / f"scrub_{repeat}.movix.json",
        media_path=long_gop,
        duration=Time.seconds(6),
    )
    observation = PreviewObservation()
    harness = WorkspacePreviewHarness(offscreen=not native)
    probe = ScrubProbe()
    try:
        harness.begin_observation(observation)
        harness.open(project)
        harness.attach_runtime_observation()
        runtime = harness.preview_runtime
        coordinator = harness.coordinator

        if no_coalesce:
            # Analysis-only reproduction of the pre-coalescing behavior: one
            # authoritative seek per pointer sample. It restores no product
            # path; it exists only to produce the A/B comparison row.
            def direct_update(target, _runtime=runtime):
                if _runtime._coordinator.state.requested_playing:
                    _runtime._coordinator.pause()
                if _runtime._controller is not None:
                    _runtime._controller.display_state(
                        _runtime._coordinator.seek(target)
                    )
                _runtime._forward_observation()
                _runtime._deliver_transport_position()

            runtime.update_scrub = direct_update

        original_update = runtime.update_scrub
        original_seek = coordinator.seek
        original_cancel = coordinator._cancel_workers

        def update_scrub(target):
            probe.intents += 1
            return original_update(target)

        def seek(at):
            state = original_seek(at)
            probe.seeks += 1
            probe.generations.add(state.generation)
            return state

        def cancel_workers(generation):
            probe.cancels += 1
            return original_cancel(generation)

        runtime.update_scrub = update_scrub
        coordinator.seek = seek
        coordinator._cancel_workers = cancel_workers

        targets = _sweep_targets(updates)
        actions: list[tuple[int, Callable[[], None]]] = []
        cursor = 300
        actions.append((cursor, harness.start_scrub))
        for target in targets:
            actions.append(
                (cursor, lambda target=target: harness.update_scrub(target))
            )
            cursor += interval_ms
        release_ms = cursor + 20
        actions.append((release_ms, harness.release_scrub))
        actions.append((release_ms + 1_500, lambda: None))

        harness.run_scenario(run_ms=release_ms + 1_700, actions=tuple(actions))
        counts = harness.end_observation_window()
        summary = observation.summary()
    finally:
        harness.close()
        observation.close()

    return {
        "repeat": repeat,
        "mode": "no_coalesce" if no_coalesce else "coalesced",
        "probe": probe.summary(),
        "counters": summary["counters"],
        "latencies": summary["latencies"],
        "state": {
            "late_video_drop": counts.late_video_drop,
            "buffering_entries": counts.buffering_entries,
            "final_status": counts.final_status,
            "final_visual": counts.final_visual,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--updates", type=int, default=120)
    parser.add_argument("--interval-ms", type=int, default=8)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--native", action="store_true")
    parser.add_argument(
        "--no-coalesce",
        action="store_true",
        help="analysis-only A/B: issue a seek for every pointer sample",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=DEFAULT_WORKSPACE,
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_WORKSPACE / "artifacts" / "scrub_coalescing.json",
    )
    arguments = parser.parse_args()
    if arguments.updates < 2 or arguments.interval_ms <= 0 or arguments.repeats < 1:
        parser.error("updates >= 2, interval-ms > 0 and repeats >= 1 are required")
    output = arguments.output.resolve()
    temp_root = (REPO_ROOT / "tests" / ".tmp").resolve()
    tool_root = (Path(__file__).resolve().parent / "artifacts").resolve()
    if not output.is_relative_to(temp_root) and not output.is_relative_to(
        tool_root
    ):
        parser.error(
            "output must stay under tests/.tmp or the tool artifacts directory"
        )

    results = [
        _run_once(
            arguments.workspace,
            updates=arguments.updates,
            interval_ms=arguments.interval_ms,
            native=arguments.native,
            no_coalesce=arguments.no_coalesce,
            repeat=repeat,
        )
        for repeat in range(arguments.repeats)
    ]
    report = {
        "tool": "preview_workspace_baseline/scrub_coalescing",
        "mode": "no_coalesce" if arguments.no_coalesce else "coalesced",
        "updates": arguments.updates,
        "interval_ms": arguments.interval_ms,
        "repeats": arguments.repeats,
        "results": results,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for result in results:
        print(
            f"repeat={result['repeat']} "
            f"intents={result['probe']['scrub_intents']} "
            f"seeks={result['probe']['coordinator_seeks']} "
            f"generations={result['probe']['distinct_generations']} "
            f"cancels={result['probe']['worker_cancels']} "
            f"accepted={result['counters'].get('accepted_deliveries', 0)} "
            f"panel_frames={result['counters'].get('panel_frames_applied', 0)}"
        )
    print(f"report={output.relative_to(REPO_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
