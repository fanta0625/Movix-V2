"""Opt-in memory ledger for the formal Workspace Program Preview.

Run from the repository root, for example:

    python tools/perf/preview_memory_ledger/main.py \
        --media "C:/Users/me/Videos/recording.mp4" --canvas 1920x1080

The tool drives the real ``WorkspaceWindow`` (project open, real Play/Pause,
Preview playhead seeks, Timeline zoom and scroll, project tab close, repeat
open/play/close cycles), samples this process and its children, and writes one
JSON report under ``tests/.tmp/preview-memory-ledger/``.

Steady playback is *verified*: every window starts from a defined position via
the real controls, and is only valid while the transport stays playing, the
program position advances and new frames are accepted. A paused, ended, stalled
or frame-starved window aborts the run instead of producing a flat "plateau".
When the observation is longer than the Clip, the pass is replayed explicitly
and the report says "repeated playback", never one uninterrupted pass.

It is analysis-only: nothing in ``src/`` imports it, the product path carries no
sampling, no timer and no disk logging, and no memory threshold is encoded. A
run is regression and diagnostic evidence, never physical-window/DPI/present/
sound/GPU acceptance, and it must not be added to default pytest.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fractions import Fraction
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from typing import Any


def _bootstrap() -> Path:
    root = Path(__file__).resolve().parents[3]
    for candidate in (root / "src", root, Path(__file__).resolve().parent):
        text = str(candidate)
        if text not in sys.path:
            sys.path.insert(0, text)
    return root


REPO_ROOT = _bootstrap()

from process_memory import (  # noqa: E402
    ProcessMemorySampler,
    exited_process_report,
    gpu_process_memory,
)
from owners import ledger  # noqa: E402
from playback import (  # noqa: E402
    DEFAULT_MIN_PROGRESS_RATIO,
    DEFAULT_PASS_MARGIN_SECONDS,
    DEFAULT_STALL_SECONDS,
    PlaybackEvidenceError,
    PlaybackSample,
    PlaybackThresholds,
    abort_reason,
    evaluate_playback_window,
    needs_replay,
    plan_playback,
)
from workspace import (  # noqa: E402
    LedgerWorkspace,
    build_empty_project,
    build_project,
    canvas_from_text,
    media_identity,
)


_DEFAULT_WORKSPACE_DIR = REPO_ROOT / "tests" / ".tmp" / "preview-memory-ledger"

# Transport polling is much finer than the memory sampling interval: a paused
# or ended transport must be detected inside a window, not only at its end.
_PLAYBACK_POLL_SECONDS = 0.01


@dataclass(slots=True)
class PhaseRecord:
    """One bounded observation window plus the owner snapshot that ends it."""

    name: str
    description: str
    seconds: float = 0.0
    statistics: dict[str, Any] = field(default_factory=dict)
    owners: dict[str, Any] = field(default_factory=dict)
    notes: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "description": self.description,
            "window_seconds": round(self.seconds, 2),
            "memory": self.statistics,
            "owners": self.owners,
            "notes": self.notes,
        }


class PhaseObserver:
    """Sample one bounded window and attach the owner ledger at its end."""

    def __init__(self, sampler: ProcessMemorySampler) -> None:
        self._sampler = sampler

    @property
    def sampler(self) -> ProcessMemorySampler:
        return self._sampler

    def observe(
        self,
        *,
        name: str,
        description: str,
        action: Any,
        workspace: LedgerWorkspace | None = None,
        notes: dict[str, Any] | None = None,
    ) -> PhaseRecord:
        started = time.monotonic()
        start_index = len(self._sampler.samples)
        action()
        record = PhaseRecord(
            name=name,
            description=description,
            seconds=time.monotonic() - started,
            statistics=self._sampler.window(start_index).as_dict(),
            notes=dict(notes or {}),
        )
        if workspace is not None:
            window = workspace.window
            record.owners = ledger(window, workspace.current_runtime())
            record.notes.setdefault("transport", workspace.transport())
        return record


def _playback_thresholds(
    args: argparse.Namespace,
    clip_seconds: float,
    target_seconds: float,
) -> PlaybackThresholds:
    return PlaybackThresholds(
        target_seconds=target_seconds,
        clip_duration_seconds=clip_seconds,
        expected_frames_per_second=30.0,
        min_progress_ratio=args.min_progress_ratio,
        stall_seconds=args.stall_seconds,
    )


def _sample_playback(
    workspace: LedgerWorkspace,
    thresholds: PlaybackThresholds,
    seconds: float,
    *,
    stop_on_invalid: bool,
) -> tuple[list[PlaybackSample], str | None]:
    """Poll transport/frame facts for one bounded wall-clock window."""

    samples: list[PlaybackSample] = []
    started = time.monotonic()
    deadline = started + seconds
    fatal: str | None = None
    next_abort_check = started
    while True:
        workspace.process_events()
        snapshot = workspace.transport_snapshot()
        elapsed = time.monotonic() - started
        samples.append(
            PlaybackSample(
                elapsed_seconds=elapsed,
                position_seconds=Fraction(snapshot.get("position_seconds", 0)),
                frame_seconds=(
                    None
                    if snapshot.get("frame_seconds") is None
                    else Fraction(snapshot["frame_seconds"])
                ),
                requested_playing=bool(snapshot.get("requested_playing")),
                playback_status=str(snapshot.get("playback_status", "unknown")),
                visual_status=str(snapshot.get("visual_status", "unknown")),
                error=snapshot.get("error"),
            )
        )
        now = time.monotonic()
        if stop_on_invalid and now >= next_abort_check:
            fatal = abort_reason(samples, thresholds)
            next_abort_check = now + 0.5
            if fatal is not None:
                break
        if now >= deadline:
            break
        time.sleep(_PLAYBACK_POLL_SECONDS)
    return samples, fatal


def _playback_window(
    observer: PhaseObserver,
    workspace: LedgerWorkspace,
    args: argparse.Namespace,
    thresholds: PlaybackThresholds,
    *,
    index: int,
    replay_seconds_before: float,
) -> dict[str, Any]:
    """Measure one window of verified playback and reject a fake plateau."""

    sampler = observer.sampler
    memory_start = len(sampler.samples)
    samples, fatal = _sample_playback(
        workspace,
        thresholds,
        thresholds.target_seconds,
        stop_on_invalid=True,
    )
    evidence = evaluate_playback_window(samples, thresholds)
    window = {
        "index": index,
        "seconds": thresholds.target_seconds,
        "memory": sampler.window(memory_start).as_dict(),
        "owners": ledger(workspace.window, workspace.current_runtime()),
        "transport": workspace.transport(),
        "playback": evidence.as_dict(),
        "replay_seconds_before": round(replay_seconds_before, 3),
    }
    if fatal is not None and not evidence.valid:
        window["playback"]["early_abort"] = fatal
    memory = window["memory"]
    playback = window["playback"]
    print(
        f"  window {index} peak pws {memory['peak_mb'].get('pws')} "
        f"steady pws {memory['steady_mb'].get('pws')} "
        f"slope priv {memory['slope_mb_per_minute'].get('priv')} MB/min "
        f"advanced {playback['advanced_seconds']}s "
        f"frames {playback['frames_delivered']} "
        f"paused {playback['paused_seconds']}s "
        f"replay {window['replay_seconds_before']}s",
        flush=True,
    )
    if not evidence.valid:
        reasons = ", ".join(evidence.reasons)
        raise PlaybackEvidenceError(
            f"playback window {index} is invalid ({reasons}): no "
            "playback memory evidence may be reported",
            window,
        )
    return window


def _steady_playback_phase(
    observer: PhaseObserver,
    workspace: LedgerWorkspace,
    args: argparse.Namespace,
    project_info: dict[str, Any],
) -> PhaseRecord:
    """Measure verified playback windows inside the real Project length.

    A window that does not contain playing, advancing and frame-delivering
    playback is invalid and aborts the run; flat memory next to a paused or
    ended Preview is not a plateau.  When the requested total exceeds one
    uninterrupted pass over the Clip, the pass stops before EOS and the Clip is
    replayed explicitly, with every boundary recorded separately.
    """

    clip_seconds = float(project_info["clip_duration_seconds"])
    plan = plan_playback(
        window_seconds=args.play_seconds,
        clip_duration_seconds=clip_seconds,
        total_windows=max(1, args.steady_windows),
        pass_margin_seconds=args.play_margin_seconds,
    )
    thresholds = _playback_thresholds(args, clip_seconds, plan.window_seconds)
    sampler = observer.sampler
    started = time.monotonic()
    start_index = len(sampler.samples)
    startup = workspace.start_verified_playback(0.0)
    startup_seconds = startup["wall_seconds"]
    windows: list[dict[str, Any]] = []
    replays: list[dict[str, Any]] = []
    index = 0
    replay_seconds_before = 0.0
    while index < plan.total_windows:
        index += 1
        windows.append(
            _playback_window(
                observer,
                workspace,
                args,
                thresholds,
                index=index,
                replay_seconds_before=replay_seconds_before,
            )
        )
        replay_seconds_before = 0.0
        if index >= plan.total_windows:
            break
        snapshot = workspace.transport_snapshot()
        position = float(snapshot.get("position_seconds", 0.0))
        remaining = clip_seconds - position
        if not needs_replay(
            position_seconds=position,
            clip_duration_seconds=clip_seconds,
            window_seconds=plan.window_seconds,
            pass_margin_seconds=args.play_margin_seconds,
        ):
            continue
        boundary = workspace.replay_to_start()
        boundary["pass_index"] = len(replays) + 1
        boundary["next_window_index"] = index + 1
        boundary["position_seconds_before_replay"] = round(position, 3)
        boundary["remaining_clip_seconds_before_replay"] = round(remaining, 3)
        replays.append(boundary)
        replay_seconds_before = boundary["wall_seconds"]
        print(
            f"  replay {len(replays)} (position {position:.2f}s, "
            f"remaining {remaining:.2f}s) "
            f"{boundary['wall_seconds']}s -> position 0",
            flush=True,
        )
    workspace.pause()
    replay_count = len(replays)
    label = (
        "continuous playback"
        if replay_count == 0
        else (
            f"repeated playback ({replay_count} explicit "
            f"replay{'s' if replay_count != 1 else ''})"
        )
    )
    observed_seconds = round(
        sum(window["playback"]["observed_seconds"] for window in windows), 3
    )
    playback_totals = {
        "windows": len(windows),
        "window_seconds": plan.window_seconds,
        "observed_seconds": observed_seconds,
        "advanced_seconds": round(
            sum(window["playback"]["advanced_seconds"] for window in windows), 3
        ),
        "frames_delivered": sum(
            window["playback"]["frames_delivered"] for window in windows
        ),
        "paused_seconds": round(
            sum(window["playback"]["paused_seconds"] for window in windows), 3
        ),
        "startup_seconds": startup_seconds,
        "replay_seconds": round(
            sum(boundary["wall_seconds"] for boundary in replays), 3
        ),
        "replay_count": replay_count,
        "program_seconds_per_wall_second": (
            round(
                sum(
                    window["playback"]["advanced_seconds"]
                    for window in windows
                )
                / observed_seconds,
                3,
            )
            if observed_seconds > 0
            else 0.0
        ),
        "label": label,
        "continuity": (
            "one uninterrupted playback pass over the Clip"
            if replay_count == 0
            else (
                f"repeated playback: {replay_count} explicit "
                f"replay{'s' if replay_count != 1 else ''} after the "
                f"Clip end; not one uninterrupted "
                f"{observed_seconds:.0f}s playback"
            )
        ),
    }
    record = PhaseRecord(
        name="4_verified_playback",
        description=(
            f"Verified Program playback after FULL_SCAN_READY: {label}, "
            f"{len(windows)} windows of {plan.window_seconds:g}s inside the "
            f"{clip_seconds:g}s Clip; each window requires advancing "
            "position and new accepted frames."
        ),
        seconds=time.monotonic() - started,
        statistics=sampler.window(start_index).as_dict(),
        notes={
            "validation_start": workspace.validation_state(),
            "plan": plan.as_dict(),
            "startup": startup,
            "windows": windows,
            "replay_boundaries": replays,
            "playback_totals": playback_totals,
        },
    )
    record.owners = ledger(workspace.window, workspace.current_runtime())
    record.notes.setdefault("transport", workspace.transport())
    print(
        f"  playback: {playback_totals['label']}, "
        f"advanced {playback_totals['advanced_seconds']}s, "
        f"replays {playback_totals['replay_count']} "
        f"({playback_totals['replay_seconds']}s), "
        f"startup {playback_totals['startup_seconds']}s",
        flush=True,
    )
    return record


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Measure the formal Workspace Preview memory profile by phase."
        )
    )
    parser.add_argument(
        "--media",
        type=Path,
        required=False,
        help="Local video file to measure (required unless --worker).",
    )
    parser.add_argument(
        "--canvas",
        default="1920x1080",
        help="Program canvas as WIDTHxHEIGHT (default 1920x1080).",
    )
    parser.add_argument(
        "--window",
        default="1920x1080",
        help="Workspace window size as WIDTHxHEIGHT (default 1920x1080).",
    )
    parser.add_argument(
        "--play-seconds",
        type=float,
        default=30.0,
        help=(
            "Length of each verified playback window (default 30); it must "
            "fit inside the Clip length."
        ),
    )
    parser.add_argument(
        "--idle-seconds",
        type=float,
        default=8.0,
        help="Length of each bounded idle/decode-free window (default 8).",
    )
    parser.add_argument(
        "--steady-windows",
        type=int,
        default=3,
        help=(
            "Verified playback windows that must each be measured to tell "
            "warm-up, allocator retention and sustained growth apart "
            "(default 3)."
        ),
    )
    parser.add_argument(
        "--play-margin-seconds",
        type=float,
        default=DEFAULT_PASS_MARGIN_SECONDS,
        help=(
            "Distance from the Clip end at which a playback pass stops so "
            "scheduling jitter cannot reach EOS (default 2)."
        ),
    )
    parser.add_argument(
        "--stall-seconds",
        type=float,
        default=DEFAULT_STALL_SECONDS,
        help=(
            "Longest tolerated window without a position or frame advance "
            "before the window is invalid (default 5)."
        ),
    )
    parser.add_argument(
        "--min-progress-ratio",
        type=float,
        default=DEFAULT_MIN_PROGRESS_RATIO,
        help=(
            "Minimum program seconds advanced per wall second for a valid "
            "window; below-realtime playback is reported, not hidden "
            "(default 0.25)."
        ),
    )
    parser.add_argument(
        "--seek-rounds",
        type=int,
        default=2,
        help="Seek/scroll/zoom rounds in the interaction phase (default 2).",
    )
    parser.add_argument(
        "--scan-timeout",
        type=float,
        default=600.0,
        help="Bound on waiting for the background FULL_SCAN (default 600).",
    )
    parser.add_argument(
        "--cycles",
        type=int,
        default=3,
        help="Open/play/close cycles in the repeat phase (default 3).",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.2,
        help="Memory sampling interval in seconds (default 0.2).",
    )
    parser.add_argument(
        "--source-seconds",
        default="60",
        help="Clip length in seconds (default 60).",
    )
    parser.add_argument(
        "--gpu",
        action="store_true",
        help="Query one PDH GPU Process Memory counter set per phase.",
    )
    parser.add_argument(
        "--no-components",
        action="store_true",
        help="Skip the isolated per-layer component measurements.",
    )
    parser.add_argument(
        "--native-window",
        action="store_true",
        help="Use the platform window instead of the offscreen platform.",
    )
    parser.add_argument(
        "--no-memory-sampling",
        action="store_true",
        help="Disable process sampling (owner ledger only).",
    )
    parser.add_argument(
        "--in-process",
        action="store_true",
        help="Run the worker in this process instead of a child process.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Report path (default tests/.tmp/preview-memory-ledger/artifacts).",
    )
    parser.add_argument(
        "--worker",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--worker-output",
        type=Path,
        default=None,
        help=argparse.SUPPRESS,
    )
    return parser.parse_args(argv)


def _configuration(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "media": str(args.media),
        "canvas": list(canvas_from_text(args.canvas)),
        "window": list(canvas_from_text(args.window)),
        "play_seconds": args.play_seconds,
        "steady_windows": args.steady_windows,
        "play_margin_seconds": args.play_margin_seconds,
        "stall_seconds": args.stall_seconds,
        "min_progress_ratio": args.min_progress_ratio,
        "seek_rounds": args.seek_rounds,
        "idle_seconds": args.idle_seconds,
        "scan_timeout": args.scan_timeout,
        "cycles": args.cycles,
        "sampling_interval_s": args.interval,
        "source_seconds": args.source_seconds,
        "gpu_query": args.gpu,
        "platform": "native" if args.native_window else "offscreen",
        "memory_sampling": not args.no_memory_sampling,
        "metrics": {
            "ws": "Working Set (psutil rss); shared pages included",
            "pws": "Private Working Set (psutil memory_full_info().uss)",
            "priv": "Private Bytes / commit (psutil memory_info().private)",
        },
        "excluded": [
            "GPU dedicated/shared memory is reported separately, never added",
            "Python tracemalloc cannot attribute native/FFmpeg/Qt heap",
        ],
    }


def _environment() -> dict[str, Any]:
    record: dict[str, Any] = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
    }
    try:
        import PySide6

        record["pyside6"] = PySide6.__version__
    except ImportError:
        record["pyside6"] = None
    try:
        import av

        record["pyav"] = av.__version__
    except ImportError:
        record["pyav"] = None
    try:
        import psutil

        record["psutil"] = psutil.__version__
    except ImportError:
        record["psutil"] = None
    return record


def _run_components(media: Path, artifact_dir: Path) -> dict[str, Any]:
    """Measure each physical decode layer in its own short-lived process."""

    record: dict[str, Any] = {}
    script = Path(__file__).resolve().with_name("components.py")
    for mode, extra in (
        ("preview_session", ["--frames", "60"]),
        ("full_scan", []),
        ("filmstrip_decoder", ["--samples", "2"]),
    ):
        output = artifact_dir / f"component_{mode}.json"
        completed = subprocess.run(
            [
                sys.executable,
                str(script),
                mode,
                "--media",
                str(media),
                *extra,
                "--output",
                str(output),
            ],
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0 or not output.exists():
            record[mode] = {
                "available": False,
                "reason": (completed.stderr or "component run failed").strip()[-400:],
            }
            continue
        record[mode] = json.loads(output.read_text("utf-8"))
        print(f"[component {mode}] {record[mode].get('peak_delta') or record[mode].get('decode_delta')}", flush=True)
    return record


def _run_phases(args: argparse.Namespace, output: Path) -> dict[str, Any]:
    media = Path(args.media)
    if not media.is_file():
        raise SystemExit(f"media file does not exist: {media}")
    canvas = canvas_from_text(args.canvas)
    window_size = canvas_from_text(args.window)
    workdir = output.parent
    workdir.mkdir(parents=True, exist_ok=True)
    empty_project = build_empty_project(target=workdir / "empty.movix")
    project_info = build_project(
        target=workdir / "provisional.movix",
        media=media,
        canvas=canvas,
        edit_rate_numerator=30,
        edit_rate_denominator=1,
        source_seconds=Fraction(args.source_seconds),
        full_scan=False,
    )
    identity = media_identity(media)
    # Refuse an impossible measurement before opening a window or decoding:
    # one window has to fit inside the Project Clip, otherwise the only way to
    # keep "playing" would be EOS or a hidden replay.
    plan_playback(
        window_seconds=args.play_seconds,
        clip_duration_seconds=float(project_info["clip_duration_seconds"]),
        total_windows=max(1, args.steady_windows),
        pass_margin_seconds=args.play_margin_seconds,
    )
    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "tool": "tools/perf/preview_memory_ledger",
        "configuration": _configuration(args),
        "environment": _environment(),
        "media": {
            "path": str(identity.path),
            "size_bytes": identity.size_bytes,
            "modified_ns": identity.modified_ns,
            "project": project_info,
        },
        "phases": {},
        "coverage": {
            "physical_present_measured": False,
            "physical_window_measured": bool(args.native_window),
            "gpu_measured": bool(args.gpu),
            "note": (
                "Offscreen/callback execution is regression and diagnostic "
                "evidence only; it is not physical window, DPI, present or "
                "GPU occupancy acceptance."
            ),
        },
    }
    sampler = ProcessMemorySampler(
        interval_s=args.interval,
        enabled=not args.no_memory_sampling,
    )
    report["resources"] = sampler.as_dict()
    if not args.no_components:
        report["components"] = _run_components(media, workdir)
    observer = PhaseObserver(sampler)
    sampler.start()
    phases: dict[str, Any] = report["phases"]

    def add(record: PhaseRecord) -> None:
        payload = record.as_dict()
        if args.gpu:
            payload["gpu"] = gpu_process_memory()
        phases[record.name] = payload
        memory = record.statistics
        print(
            f"[{record.name}] {record.seconds:6.1f}s "
            f"peak pws {memory.get('peak_mb', {}).get('pws')} MB "
            f"steady pws {memory.get('steady_mb', {}).get('pws')} MB "
            f"peak priv {memory.get('peak_mb', {}).get('priv')} MB",
            flush=True,
        )

    try:
        with LedgerWorkspace(
            offscreen=not args.native_window,
            window_size=window_size,
        ) as workspace:
            workspace.open_window()

            def empty_project_step() -> None:
                workspace.open_window()
                workspace.process_events()
                workspace.run_events(args.idle_seconds)

            add(
                observer.observe(
                    name="1_empty_project",
                    description=(
                        "Application started with a real empty Project open, "
                        "no media, no decode."
                    ),
                    action=empty_project_step,
                    workspace=workspace,
                )
            )
            workspace.close_window()

            add(
                observer.observe(
                    name="2_imported_not_playing",
                    description=(
                        "Project with the 4K asset and Clip opened, first "
                        "accepted frame shown, transport paused."
                    ),
                    action=lambda: _open_and_settle(
                        workspace, project_info["project_path"], args
                    ),
                    workspace=workspace,
                )
            )
            validation_at_start = workspace.validation_state()
            clip_seconds = float(project_info["clip_duration_seconds"])
            scan_play_seconds = min(
                max(1.0, args.play_seconds),
                max(1.0, clip_seconds - args.play_margin_seconds),
            )
            scan_thresholds = _playback_thresholds(
                args, clip_seconds, scan_play_seconds
            )
            scan_notes: dict[str, Any] = {
                "validation_start": validation_at_start
            }

            def scan_playback() -> None:
                scan_notes["startup"] = workspace.start_verified_playback(0.0)
                samples, fatal = _sample_playback(
                    workspace,
                    scan_thresholds,
                    scan_play_seconds,
                    stop_on_invalid=False,
                )
                evidence = evaluate_playback_window(samples, scan_thresholds)
                scan_notes["playback"] = evidence.as_dict()
                if fatal is not None:
                    scan_notes["playback"]["early_abort"] = fatal
                scan_notes["validation_after_playback"] = (
                    workspace.validation_state()
                )
                scan_notes["seconds"] = round(scan_play_seconds, 3)

            add(
                observer.observe(
                    name="3_full_scan_playing",
                    description=(
                        "Verified Program playback while the background "
                        "FULL_SCAN of the same file is still running; the "
                        "window is bounded to the Clip length."
                    ),
                    action=scan_playback,
                    workspace=workspace,
                    notes=scan_notes,
                )
            )

            def wait_for_scan() -> None:
                workspace.pause()
                finished, waited_ms = workspace.wait_validation(
                    "full_scan_ready", timeout_s=args.scan_timeout
                )
                phases["3_full_scan_playing"]["notes"][
                    "scan_finished_after_playback_ms"
                ] = round(waited_ms, 1)
                phases["3_full_scan_playing"]["notes"][
                    "scan_finished"
                ] = finished

            wait_for_scan()

            add(_steady_playback_phase(observer, workspace, args, project_info))

            seek_rounds: list[dict[str, Any]] = []

            def seek_scroll_zoom() -> None:
                workspace.pause()
                for round_index in range(max(1, args.seek_rounds)):
                    for seconds in (2, 12, 30, 5, 45, 18, 1, 38, 24, 9, 52, 15):
                        workspace.seek_seconds(seconds)
                        workspace.run_events(0.35)
                    workspace.zoom_timeline(8)
                    workspace.scroll_timeline(12)
                    workspace.scroll_timeline(-12)
                    workspace.zoom_timeline(-8)
                    workspace.run_events(2.0)
                    seek_rounds.append(
                        {
                            "index": round_index + 1,
                            "seeks": 12,
                            "owners": ledger(
                                workspace.window, workspace.current_runtime()
                            ),
                        }
                    )

            seek_phase = observer.observe(
                name="5_seek_scroll_zoom",
                description=(
                    "Repeated rounds of Preview playhead seeks plus Timeline "
                    "zoom in/out and horizontal scrolling, paused: the budget "
                    "must not grow with the seek count."
                ),
                action=seek_scroll_zoom,
                workspace=workspace,
            )
            seek_phase.notes["seek_rounds"] = seek_rounds
            add(seek_phase)

            add(
                observer.observe(
                    name="6_paused_settle",
                    description=(
                        "Bounded idle observation after the last seek: does "
                        "anything keep growing with no user intent?"
                    ),
                    action=lambda: (
                        workspace.pause(),
                        workspace.run_events(args.idle_seconds),
                    ),
                    workspace=workspace,
                )
            )

            def close_tab() -> None:
                workspace.close_tab()
                workspace.run_events(2.0)

            add(
                observer.observe(
                    name="7_tab_closed",
                    description=(
                        "The measured tab is closed and answered Discard; the "
                        "runtime, decoders, caches and images must be released."
                    ),
                    action=close_tab,
                    workspace=workspace,
                )
            )

            for cycle in range(1, args.cycles + 1):
                def cycle_step() -> None:
                    _open_and_settle(
                        workspace, project_info["project_path"], args
                    )
                    workspace.play()
                    workspace.run_events(
                        min(
                            max(6.0, args.play_seconds / 4),
                            max(1.0, clip_seconds - args.play_margin_seconds),
                        )
                    )
                    workspace.pause()
                    workspace.close_tab()
                    workspace.run_events(2.0)

                add(
                    observer.observe(
                        name=f"8_reopen_cycle_{cycle}",
                        description=(
                            "Open, play, close the same Project again: the "
                            "cycle must not accumulate this tab's resources."
                        ),
                        action=cycle_step,
                        workspace=workspace,
                    )
                )
    finally:
        sampler.stop()

    worker_pid = os.getpid()
    report["process_exit"] = {
        "pid": worker_pid,
        "final_samples": [sample.as_dict() for sample in sampler.samples[-3:]],
        "note": (
            "Memory returned to the OS after the process exits is not "
            "lifecycle evidence; the phases above are."
        ),
    }
    report["peak"] = _overall_peak(sampler)
    return report


def _open_and_settle(
    workspace: LedgerWorkspace,
    project_path: str,
    args: argparse.Namespace,
) -> None:
    workspace.open_project(Path(project_path))
    workspace.run_events(max(2.0, args.idle_seconds / 2))


def _overall_peak(sampler: ProcessMemorySampler) -> dict[str, Any]:
    samples = sampler.samples
    if not samples:
        return {}
    return {
        "samples": len(samples),
        "peak_ws_mb": round(max(sample.ws for sample in samples) / 1e6, 1),
        "peak_pws_mb": round(max(sample.pws for sample in samples) / 1e6, 1),
        "peak_priv_mb": round(max(sample.priv for sample in samples) / 1e6, 1),
        "peak_threads": max(sample.threads for sample in samples),
        "peak_child_processes": max(sample.child_count for sample in samples),
    }


def _write_report(report: dict[str, Any], output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), "utf-8")
    return output


def _run_parent(args: argparse.Namespace, output: Path) -> int:
    worker_output = output.with_suffix(".worker.json")
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker",
        "--media",
        str(Path(args.media).resolve()),
        "--canvas",
        args.canvas,
        "--window",
        args.window,
        "--play-seconds",
        str(args.play_seconds),
        "--steady-windows",
        str(args.steady_windows),
        "--play-margin-seconds",
        str(args.play_margin_seconds),
        "--stall-seconds",
        str(args.stall_seconds),
        "--min-progress-ratio",
        str(args.min_progress_ratio),
        "--seek-rounds",
        str(args.seek_rounds),
        "--idle-seconds",
        str(args.idle_seconds),
        "--scan-timeout",
        str(args.scan_timeout),
        "--cycles",
        str(args.cycles),
        "--interval",
        str(args.interval),
        "--source-seconds",
        str(args.source_seconds),
        "--worker-output",
        str(worker_output.resolve()),
    ]
    if args.gpu:
        command.append("--gpu")
    if args.native_window:
        command.append("--native-window")
    if args.no_memory_sampling:
        command.append("--no-memory-sampling")
    if args.no_components:
        command.append("--no-components")
    environment = dict(os.environ)
    environment.setdefault("QT_QPA_PLATFORM", "offscreen")
    started = time.monotonic()
    completed = subprocess.run(command, env=environment)
    elapsed = time.monotonic() - started
    if not worker_output.exists():
        print(
            f"worker exited with {completed.returncode} and wrote no report",
            file=sys.stderr,
        )
        return completed.returncode or 1
    report = json.loads(worker_output.read_text("utf-8"))
    worker_pid = int(report.get("process_exit", {}).get("pid", -1))
    report["process_exit"]["exit"] = exited_process_report(worker_pid)
    report["process_exit"]["worker_wall_seconds"] = round(elapsed, 1)
    report["process_exit"]["worker_returncode"] = completed.returncode
    _write_report(report, output)
    _print_summary(report, output)
    return completed.returncode


def _print_summary(report: dict[str, Any], output: Path) -> None:
    media = report.get("media", {})
    print("\n== configuration ==")
    configuration = report.get("configuration", {})
    print(f"canvas          : {configuration.get('canvas')}")
    print(f"window          : {configuration.get('window')} ({configuration.get('platform')})")
    print(f"media           : {media.get('path')} ({media.get('size_bytes', 0)/1e6:.0f} MB)")
    project = media.get("project", {})
    if project:
        print(f"source coded    : {project.get('source_coded')} scale {project.get('clip_scale')}")
    components = report.get("components", {})
    if components:
        print("\n== isolated components (process delta, MB) ==")
        for mode, record in components.items():
            if not record.get("available", True):
                print(f"{mode:20} unavailable: {record.get('reason')}")
                continue
            delta = (
                record.get("decode_peak_delta")
                or record.get("peak_delta")
                or record.get("decode_delta")
                or {}
            )
            if delta is None:
                delta = {}
            print(
                f"{mode:20} WS {delta.get('ws')} PWS {delta.get('pws')} "
                f"PB {delta.get('priv')}"
            )
    print("\n== phases (MB) ==")
    header = f"{'phase':22} {'peak PWS':>9} {'steady PWS':>11} {'peak PB':>9} {'slope PB/min':>13}"
    print(header)
    for name, phase in report.get("phases", {}).items():
        memory = phase.get("memory", {})
        peak = memory.get("peak_mb", {}) or {}
        steady = memory.get("steady_mb", {}) or {}
        slope = memory.get("slope_mb_per_minute", {}) or {}
        print(
            f"{name:22} {_value(peak.get('pws')):>9} "
            f"{_value(steady.get('pws')):>11} "
            f"{_value(peak.get('priv')):>9} "
            f"{_value(slope.get('priv')):>13}"
        )
    playback = report.get("phases", {}).get("4_verified_playback", {}).get(
        "notes", {}
    )
    totals = playback.get("playback_totals")
    if totals:
        print("\n== verified playback ==")
        print(f"label           : {totals.get('label')}")
        print(
            f"windows         : {totals.get('windows')} x "
            f"{totals.get('window_seconds')}s, "
            f"advanced {totals.get('advanced_seconds')}s, "
            f"replays {totals.get('replay_count')} "
            f"({totals.get('replay_seconds')}s), "
            f"paused in windows {totals.get('paused_seconds')}s, "
            f"startup {totals.get('startup_seconds')}s"
        )
        print(f"continuity      : {totals.get('continuity')}")
    peak = report.get("peak", {})
    print(
        f"\nprocess peak    : PWS {peak.get('peak_pws_mb')} MB, "
        f"PB {peak.get('peak_priv_mb')} MB, "
        f"WS {peak.get('peak_ws_mb')} MB, threads {peak.get('peak_threads')}"
    )
    exit_record = report.get("process_exit", {})
    print(
        f"process exit    : alive {exit_record.get('exit', {}).get('process_alive')}, "
        f"children {exit_record.get('exit', {}).get('child_residue')}"
    )
    print(f"\nreport          : {output}")


def _value(value: Any) -> str:
    """Format a possibly missing measurement without raising."""

    return "-" if value is None else str(value)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    output = Path(
        args.output or (_DEFAULT_WORKSPACE_DIR / "artifacts" / "latest.json")
    ).resolve()
    if args.worker:
        worker_output = args.worker_output or output
        try:
            report = _run_phases(args, worker_output)
        except PlaybackEvidenceError as error:
            print(f"invalid playback evidence: {error}", file=sys.stderr)
            print(
                json.dumps(error.evidence, indent=2, ensure_ascii=False),
                file=sys.stderr,
            )
            raise
        _write_report(report, worker_output)
        return 0
    if args.media is None:
        raise SystemExit("--media is required")
    if args.in_process:
        target = Path(output)
        report = _run_phases(args, target)
        _write_report(report, target)
        _print_summary(report, target)
        return 0
    return _run_parent(args, Path(output))


if __name__ == "__main__":
    raise SystemExit(main())
