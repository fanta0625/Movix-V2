"""Opt-in measurement of the Program Preview cadence under each master clock.

Run from the repository root on Windows, for example:

    python tools/perf/preview_av_cadence/main.py --tag steady-120 --start 120
    python tools/perf/preview_av_cadence/main.py --start 120 --no-audio
    python tools/perf/preview_av_cadence/main.py --start 120 --phases

The tool opens the real 3840x2088 screen recording through the formal
``WorkspaceWindow``/``WorkspaceDriver`` composition, drives the formal Program
transport and records bounded monotonic samples at existing production
boundaries: the audio-device observation (raw progress and its granularity),
the accepted master-clock position, every issued Program demand and accepted
frame, the displayed-frame cadence and frame intervals, and the GUI-thread cost
of the Preview publication chain.

Two questions it answers without guessing:

* does the device clock reading itself quantise the schedule (``processed_step``
  and ``video_time_step`` histograms), or do the skipped Program frames line up
  with slow scheduler turns (``pump_interval`` tail)?
* which GUI consumer dominates a turn (``gui_ms_per_s`` per production owner,
  and the optional ``--no-transport`` / ``--no-panel`` attribution cut-offs).

It is an observation harness, not a product path: nothing in ``src/`` imports
it, no threshold is encoded, and it must not be added to default pytest. An
offscreen run is an application-level observation, never physical present,
sound, DPI or RHI evidence; ``--native`` only switches the Qt platform plugin.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
import json
import os
from pathlib import Path
import platform
import statistics
import sys
import threading
import time


def _bootstrap() -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    for candidate in (str(repo_root / "src"), str(repo_root)):
        if candidate not in sys.path:
            sys.path.insert(0, candidate)
    return repo_root


REPO_ROOT = _bootstrap()

DEFAULT_MEDIA = Path("C:/Users/xin/Videos/屏幕录制 2026-11-01 135759.mp4")
DEFAULT_PROXY_CACHE = (
    REPO_ROOT / "tests" / ".tmp" / "proxy-policy" / "perf" / "proxies"
)
DEFAULT_OUTPUT = REPO_ROOT / "tests" / ".tmp" / "preview-av-cadence"

MAIN_THREAD = threading.get_ident()
STATS: dict[str, dict[str, float]] = defaultdict(
    lambda: {"calls": 0, "total_ms": 0.0, "max_ms": 0.0, "other_threads": 0}
)


def _record(label: str, began: float) -> None:
    entry = STATS[label]
    cost = (time.perf_counter() - began) * 1000
    entry["calls"] += 1
    entry["total_ms"] += cost
    entry["max_ms"] = max(entry["max_ms"], cost)
    if threading.get_ident() != MAIN_THREAD:
        entry["other_threads"] += 1


def _wrap(owner: object, name: str, label: str) -> None:
    original = getattr(owner, name)

    def timed(*args, **kwargs):
        began = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            _record(label, began)

    setattr(owner, name, timed)


def _percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {"count": 0}
    ordered = sorted(values)

    def at(fraction: float) -> float:
        index = min(len(ordered) - 1, int(round(fraction * (len(ordered) - 1))))
        return round(ordered[index], 3)

    return {
        "count": len(ordered),
        "p50": at(0.5),
        "p95": at(0.95),
        "p99": at(0.99),
        "max": round(ordered[-1], 3),
    }


def _histogram(values: list[float], *, limit: int = 16) -> dict[str, int]:
    buckets: dict[str, int] = defaultdict(int)
    for value in values:
        buckets[str(round(value, 1))] += 1
    return dict(
        sorted(buckets.items(), key=lambda item: float(item[0]))[:limit]
    )


@dataclass(frozen=True, slots=True)
class RunConfig:
    media: Path
    proxy_cache: Path
    clip_seconds: int
    start: Fraction
    seconds: float
    with_audio: bool
    phases: bool
    native: bool
    no_transport: bool
    no_panel: bool
    quality: str
    tag: str
    output: Path


def _parse_args(argv: list[str] | None = None) -> RunConfig:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, default=DEFAULT_MEDIA)
    parser.add_argument("--proxy-cache", type=Path, default=DEFAULT_PROXY_CACHE)
    parser.add_argument("--clip-seconds", type=int, default=240)
    parser.add_argument(
        "--start",
        type=Fraction,
        default=Fraction(0),
        help="playback start position in seconds (e.g. 120)",
    )
    parser.add_argument("--seconds", type=float, default=6.0)
    parser.add_argument("--no-audio", action="store_true")
    parser.add_argument(
        "--phases",
        action="store_true",
        help="also measure a playing seek and a pause/seek/resume window",
    )
    parser.add_argument("--native", action="store_true")
    parser.add_argument(
        "--no-transport",
        action="store_true",
        help="attribution only: cut the Timeline playhead consumer",
    )
    parser.add_argument(
        "--no-panel",
        action="store_true",
        help="attribution only: cut the Program Monitor widget updates",
    )
    parser.add_argument(
        "--quality",
        choices=("auto", "full", "half", "quarter"),
        default="full",
        help="fixed Program Monitor raster tier for the measured window",
    )
    parser.add_argument("--tag", default="run")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    return RunConfig(
        media=args.media,
        proxy_cache=args.proxy_cache,
        clip_seconds=args.clip_seconds,
        start=args.start,
        seconds=args.seconds,
        with_audio=not args.no_audio,
        phases=args.phases,
        native=args.native,
        no_transport=args.no_transport,
        no_panel=args.no_panel,
        quality=args.quality,
        tag=args.tag,
        output=args.output,
    )


def _build_project(config: RunConfig, directory: Path) -> Path:
    """Build one committed-shape Project for the real material (public API)."""

    from movix.core import FrameRate, StreamKind, TrackKind
    from movix.media import (
        CadenceProbeMode,
        MediaLocationObservation,
        MediaUriKind,
        import_probed_asset,
        local_media_target,
        observe_media_target,
        probe_local_media,
    )
    from movix.core import Time
    from tests.core.support import make_empty_project
    from tests.ui.support.composite import av_clip, video_clip

    media = config.media.resolve()
    target = local_media_target(str(media))
    location = MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )
    probe = probe_local_media(media, cadence_probe_mode=CadenceProbeMode.NONE)
    observation = observe_media_target(
        "asset-cadence",
        target,
        location=location,
        cadence_probe_mode=CadenceProbeMode.NONE,
    )
    confirmed = tuple(
        f"video-stream-{stream.container_stream_index}"
        for stream in probe.streams
        if stream.kind is StreamKind.VIDEO
    )
    rate = next(
        (
            stream.frame_rate
            for stream in probe.streams
            if stream.kind is StreamKind.VIDEO and stream.frame_rate is not None
        ),
        FrameRate(30, 1),
    )
    project = make_empty_project(
        name="Preview A/V cadence",
        project_id="preview-av-cadence",
        edit_rate=FrameRate(int(rate.numerator), int(rate.denominator)),
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-cadence",
        name="asset-cadence",
        semantic_media_target=target,
        expected_media_baseline=observation.revision_signature,
        confirmed_stream_ids=confirmed,
    )
    from movix.core import VideoStream

    stream = next(
        value
        for value in asset.streams
        if isinstance(value, VideoStream) and value.binding is not None
    )
    duration = Time.seconds(config.clip_seconds)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    if config.with_audio:
        clip = av_clip(
            "clip-cadence",
            "asset-cadence",
            stream.id,
            "audio-stream-1",
            duration=duration,
            timeline_start=Time.zero(),
        )
    else:
        clip = video_clip(
            "clip-cadence",
            "asset-cadence",
            stream.id,
            duration=duration,
            timeline_start=Time.zero(),
        )
    editor.insert_clip("v1", clip)
    path = directory / "preview-av-cadence.movix"
    project.save_json(path)
    return path


def main(argv: list[str] | None = None) -> int:
    config = _parse_args(argv)
    if config.native:
        os.environ["QT_QPA_PLATFORM"] = "windows"
    else:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    output_dir = config.output
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = output_dir / "projects"
    work_dir.mkdir(parents=True, exist_ok=True)
    project_path = _build_project(config, work_dir)

    from PySide6 import __version__ as pyside_version
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance() or QApplication([])

    from movix.app import Workspace
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    workspace = Workspace(_proxy_cache_directory=config.proxy_cache)
    window = WorkspaceWindow(workspace=workspace)
    window.resize(1_600, 900)
    if window.open_project(project_path) is None:
        raise SystemExit("the cadence probe project could not be opened")
    window.show()
    application.processEvents()
    driver = WorkspaceDriver(window, application=application)

    _instrument(config)
    runtime = window._current_runtime().preview_runtime
    preview = driver.preview()
    driver.wait_for(
        lambda: runtime.controller is not None,
        description="preview controller",
        timeout_ms=30_000,
    )
    driver.wait_for(
        preview.has_preview_image,
        description="first Program image",
        timeout_ms=60_000,
    )
    if config.start > 0:
        from movix.core import Time

        preview.seek_to_time(Time.seconds(config.start))
        driver.wait_for(
            preview.has_preview_image,
            description="Program image at the start position",
            timeout_ms=60_000,
        )
        settle = time.monotonic() + 1.0
        while time.monotonic() < settle:
            application.processEvents()
            time.sleep(0.002)

    from movix.core import Time
    from movix.app.preview_quality import PreviewQualityChoice

    quality = {
        "auto": PreviewQualityChoice.AUTO,
        "full": PreviewQualityChoice.FULL,
        "half": PreviewQualityChoice.HALF,
        "quarter": PreviewQualityChoice.QUARTER,
    }[config.quality]
    runtime.controller.display_state(
        runtime.coordinator.set_preview_quality(quality)
    )
    driver.wait_for(
        preview.has_preview_image,
        description="Program image at the fixed raster tier",
        timeout_ms=60_000,
    )

    report = _measure(config, application, driver, runtime, preview)
    report["tool"] = {
        "name": "preview_av_cadence",
        "pyside": pyside_version,
        "platform_plugin": application.platformName(),
        "python": platform.python_version(),
        "media": str(config.media),
        "project": str(project_path),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    out = output_dir / f"cadence-{config.tag}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    print(f"report: {out}")
    from tests.ui.support import close_workspace_preview_runtimes

    close_workspace_preview_runtimes(window)
    window.close()
    application.processEvents()
    return 0


def _instrument(config: RunConfig) -> None:
    """Wrap the production owners that the measurement reports on."""

    from movix.app import _program_preview
    from movix.app.av_preview import AVPreviewCoordinator
    from movix.ui.qt import _timeline_quick_adapter, _workspace_preview
    from movix.ui.qt.av_preview_controller import QtAVPreviewController
    from movix.ui.qt.preview_panel import (
        ReferencePreviewPanel,
        _PreviewCanvasLabel,
    )
    from movix.ui.qt import product_shell

    _wrap(
        QtAVPreviewController, "display_state", "gui/controller_display_state"
    )
    _wrap(QtAVPreviewController, "pump", "gui/controller_pump")
    _wrap(
        QtAVPreviewController, "accept_qt_video_frame", "gui/accept_video_frame"
    )
    _wrap(
        AVPreviewCoordinator,
        "_sync_visual",
        "gui/_sync_visual",
    )
    _wrap(
        AVPreviewCoordinator,
        "_issue_video_request",
        "gui/_issue_video_request",
    )
    _wrap(
        AVPreviewCoordinator,
        "_sync_video_lookahead",
        "gui/_sync_video_lookahead",
    )
    _wrap(
        AVPreviewCoordinator,
        "_sync_video_cut_prewarm",
        "gui/_sync_video_cut_prewarm",
    )
    _wrap(
        AVPreviewCoordinator,
        "accept_audio_device_observation",
        "gui/accept_audio_observation",
    )
    _wrap(
        AVPreviewCoordinator,
        "_ensure_audio_fill",
        "gui/_ensure_audio_fill",
    )
    _wrap(
        _program_preview._ProgramPreviewProjection,
        "resolve_video_request",
        "gui/proj_resolve_video_request",
    )
    _wrap(
        _program_preview._ProgramPreviewProjection,
        "resolve_video_lookaheads",
        "gui/proj_resolve_lookaheads",
    )
    _wrap(
        _program_preview._ProgramPreviewProjection,
        "resolve_video_cut_prewarm",
        "gui/proj_resolve_cut_prewarm",
    )
    _wrap(ReferencePreviewPanel, "set_av_preview_state", "gui/panel_state")
    _wrap(ReferencePreviewPanel, "set_av_preview_frame", "gui/panel_frame")
    _wrap(
        ReferencePreviewPanel,
        "_render_preview_image",
        "gui/panel_render_image",
    )
    _wrap(
        ReferencePreviewPanel,
        "_project_transport_position",
        "gui/panel_playhead",
    )
    _wrap(_PreviewCanvasLabel, "paintEvent", "gui/panel_paint")
    _wrap(
        product_shell.WorkspaceWindow,
        "_accept_preview_transport_position",
        "gui/transport_position",
    )
    _wrap(
        product_shell.WorkspaceWindow,
        "_route_preview_playhead",
        "gui/route_preview_playhead",
    )
    _wrap(
        product_shell.WorkspaceWindow,
        "_publish_timeline_render",
        "gui/publish_timeline_render",
    )
    _wrap(
        product_shell.WorkspaceWindow,
        "_refresh_canvas_selection_editor",
        "gui/refresh_canvas_editor",
    )
    _wrap(
        _workspace_preview._WorkspacePreviewRuntime,
        "_on_controller_state_observed",
        "gui/runtime_state_observed",
    )
    for owner_name in dir(_timeline_quick_adapter):
        owner = getattr(_timeline_quick_adapter, owner_name)
        if isinstance(owner, type) and hasattr(owner, "_set_render_envelope"):
            _wrap(owner, "_set_render_envelope", "gui/timeline_set_envelope")
            break
    if config.no_transport:
        setattr(
            product_shell.WorkspaceWindow,
            "_accept_preview_transport_position",
            lambda self, observation: None,
        )
    if config.no_panel:
        setattr(
            ReferencePreviewPanel,
            "set_av_preview_state",
            lambda self, state: None,
        )
        setattr(
            ReferencePreviewPanel,
            "set_av_preview_frame",
            lambda self, frame: False,
        )


def _measure(
    config: RunConfig,
    application: object,
    driver: object,
    runtime: object,
    preview: object,
) -> dict[str, object]:
    from PySide6.QtCore import QObject, QTimer
    from movix.core import Time
    from movix.app.av_preview import AVPreviewCoordinator
    from movix.ui.qt.audio_playback import QtAudioDeviceAdapter

    coordinator = runtime.coordinator
    phase_marks: list[tuple[str, float]] = []
    pumps: list[dict[str, object]] = []
    observations: list[dict[str, object]] = []
    resolutions = {"calls": 0, "same": 0, "ms": 0.0}
    panel = {"calls": 0, "unchanged": 0}
    frames: list[tuple[float, float]] = []
    last_visible = [object()]
    last_resolved = [object()]
    started = [0.0]

    original_observation = QtAudioDeviceAdapter.observation

    def device_observation(self, *args, **kwargs):
        value = original_observation(self, *args, **kwargs)
        observations.append(
            {
                "wall": time.monotonic() - started[0],
                "processed": (
                    None
                    if value.processed_duration is None
                    else float(value.processed_duration.to_fraction())
                ),
                "state": value.state.value,
                "epoch": value.device_epoch,
                "discontinuity": value.discontinuity,
            }
        )
        return value

    QtAudioDeviceAdapter.observation = device_observation

    original_pump = AVPreviewCoordinator.pump

    def pump(self):
        entry = {"wall": time.monotonic() - started[0]}
        pumps.append(entry)
        began = time.perf_counter()
        try:
            return original_pump(self)
        finally:
            entry["cost_ms"] = (time.perf_counter() - began) * 1000
            state = self.state
            entry.update(
                {
                    "position": float(state.position.to_fraction()),
                    "video_time": float(state.video_time.to_fraction()),
                    "status": state.playback_status.value,
                    "visual": state.visual_status.value,
                    "epoch": state.device_epoch,
                }
            )

    AVPreviewCoordinator.pump = pump

    original_resolve = AVPreviewCoordinator._resolve_visual

    def resolve_visual(self, position):
        began = time.perf_counter()
        result = original_resolve(self, position)
        resolutions["ms"] += (time.perf_counter() - began) * 1000
        resolutions["calls"] += 1
        if result[2] == last_resolved[0]:
            resolutions["same"] += 1
        last_resolved[0] = result[2]
        return result

    AVPreviewCoordinator._resolve_visual = resolve_visual

    issued = {"count": 0}
    original_issue = AVPreviewCoordinator._issue_video_request

    def issue_request(self, request, **kwargs):
        if request is not None:
            issued["count"] += 1
        return original_issue(self, request, **kwargs)

    AVPreviewCoordinator._issue_video_request = issue_request

    from movix.ui.qt.preview_panel import ReferencePreviewPanel

    original_panel_state = ReferencePreviewPanel.set_av_preview_state

    def visible_identity(state):
        frame = state.frame
        return (
            state.playback_status,
            state.visual_status,
            state.position,
            None if frame is None else frame.presentation_time,
            None if frame is None else frame.clip_id,
            state.requested_playing,
            state.preview_quality,
            state.preview_raster_scale,
            state.error,
        )

    def panel_state(self, state):
        began = time.perf_counter()
        try:
            return original_panel_state(self, state)
        finally:
            _record("gui/panel_state", began)
            panel["calls"] += 1
            identity = visible_identity(state)
            if identity == last_visible[0]:
                panel["unchanged"] += 1
            last_visible[0] = identity

    ReferencePreviewPanel.set_av_preview_state = panel_state

    def record(state) -> None:
        now = time.monotonic()
        frame = (
            None
            if state.frame is None
            else float(state.frame.presentation_time.to_fraction())
        )
        if (
            state.visual_status.value == "frame"
            and frame is not None
            and (not frames or frames[-1][1] != frame)
        ):
            frames.append((now, frame))

    runtime.controller.state_observed.connect(record)

    class _GapFilter(QObject):
        def eventFilter(self, obj, event):
            now = time.perf_counter()
            last = gaps_last[0]
            gaps_last[0] = now
            if last is not None:
                gap = (now - last) * 1000
                if gap >= 4.0:
                    gaps.append(
                        {
                            "gap_ms": round(gap, 2),
                            "prev": gaps_name[0],
                            "prev_type": gaps_type[0],
                        }
                    )
            gaps_name[0] = type(obj).__name__
            gaps_type[0] = int(event.type())
            return False

    gaps: list[dict[str, object]] = []
    gaps_last = [None]
    gaps_name = [""]
    gaps_type = [""]
    gap_filter = _GapFilter()
    application.installEventFilter(gap_filter)

    heartbeat: list[float] = []
    heartbeat_cpu: list[float] = []
    heartbeat_last = [None, 0.0]

    def beat() -> None:
        now = time.monotonic()
        cpu = time.thread_time()
        if heartbeat_last[0] is not None:
            heartbeat.append((now - heartbeat_last[0]) * 1000)
            heartbeat_cpu.append(max(0.0, (cpu - heartbeat_last[1]) * 1000))
        heartbeat_last[0] = now
        heartbeat_last[1] = cpu

    timer = QTimer()
    timer.setInterval(1)
    timer.timeout.connect(beat)

    def pump_until(seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            application.processEvents()
            time.sleep(0.002)

    STATS.clear()
    started[0] = time.monotonic()
    began = started[0]
    cpu_at_play = time.process_time()
    heartbeat_last[0] = None
    heartbeat_last[1] = time.thread_time()
    heartbeat.clear()
    heartbeat_cpu.clear()
    gaps.clear()
    timer.start()
    try:
        preview.click_play()
        pump_until(config.seconds)
        if config.phases:
            phase_marks.append(("steady", 0.0))
            mark = time.monotonic() - began
            preview.seek_to_time(Time.seconds(config.start + 30))
            phase_marks.append(("playing_seek", mark))
            pump_until(3.0)
            mark = time.monotonic() - began
            preview.click_pause()
            preview.seek_to_time(Time.seconds(config.start + 45))
            application.processEvents()
            preview.click_play()
            phase_marks.append(("pause_seek_resume", mark))
            pump_until(3.0)
            phase_marks.append(("end", time.monotonic() - began))
    finally:
        timer.stop()
        application.removeEventFilter(gap_filter)
        elapsed = time.monotonic() - began
        cpu_seconds = time.process_time() - cpu_at_play
        if coordinator.state.requested_playing:
            preview.click_pause()
        application.processEvents()
        runtime.controller.state_observed.disconnect(record)
        state = coordinator.state

    intervals = [
        (frames[index][0] - frames[index - 1][0]) * 1000
        for index in range(1, len(frames))
    ]
    pump_intervals = [
        (pumps[index]["wall"] - pumps[index - 1]["wall"]) * 1000
        for index in range(1, len(pumps))
    ]
    processed = [
        entry["processed"]
        for entry in observations
        if entry["processed"] is not None
    ]
    processed_steps = [
        (processed[index] - processed[index - 1]) * 1000
        for index in range(1, len(processed))
    ]
    video_steps: dict[str, int] = defaultdict(int)
    for index in range(1, len(pumps)):
        before = pumps[index - 1].get("video_time")
        after = pumps[index].get("video_time")
        if before is None or after is None:
            continue
        video_steps[str(round((after - before) * 30))] += 1
    return {
        "configuration": {
            "start_seconds": str(config.start),
            "window_seconds": config.seconds,
            "with_audio": config.with_audio,
            "phases": config.phases,
            "quality": config.quality,
            "native_window": config.native,
            "no_transport": config.no_transport,
            "no_panel": config.no_panel,
        },
        "summary": {
            "wall_s": round(elapsed, 3),
            "raster_scale": str(state.preview_raster_scale),
            "clock_kind": state.clock_kind.value,
            "position_advance_s": (
                round(
                    float(pumps[-1]["position"]) - float(pumps[0]["position"]),
                    3,
                )
                if len(pumps) > 1
                else 0.0
            ),
            "frames_shown": len(frames),
            "shown_cadence_fps": (
                round((len(frames) - 1) / elapsed, 2)
                if len(frames) > 1
                else 0.0
            ),
            "frame_interval_ms": _percentiles(intervals),
            "pumps": len(pumps),
            "pump_interval_ms": _percentiles(pump_intervals),
            "pump_cost_ms": _percentiles(
                [entry["cost_ms"] for entry in pumps if "cost_ms" in entry]
            ),
            "heartbeat_interval_ms": _percentiles(heartbeat),
            "main_thread_cpu_ratio": (
                round(sum(heartbeat_cpu) / (elapsed * 1000), 3)
                if heartbeat_cpu
                else None
            ),
            "process_cpu_s": round(cpu_seconds, 3),
            "process_cpu_ratio": round(cpu_seconds / elapsed, 3),
            "audio_observations": len(observations),
            "processed_step_ms": _percentiles(processed_steps),
            "processed_step_histogram": _histogram(processed_steps),
            "processed_step_zero_count": sum(
                1 for step in processed_steps if step == 0
            ),
            "video_time_step_histogram": dict(sorted(video_steps.items())),
            "resolve_visual_calls": resolutions["calls"],
            "resolve_visual_same_identity": resolutions["same"],
            "resolve_visual_ms_per_s": round(resolutions["ms"] / elapsed, 2),
            "panel_state_calls": panel["calls"],
            "panel_state_unchanged": panel["unchanged"],
            "demands_issued": issued["count"],
            "late_video_frames": state.late_video_frames,
            "dropped_video_frames": state.dropped_video_frames,
            "skipped_video_demands": state.skipped_video_demands,
            "device_epoch": state.device_epoch,
            "playback_status": state.playback_status.value,
            "diagnostics": list(state.diagnostics)[-12:],
            "phase_marks": phase_marks,
            "event_gaps": sorted(
                gaps, key=lambda entry: -entry["gap_ms"]
            )[:10],
            "gui_ms_per_s": {
                label: round(entry["total_ms"] / elapsed, 2)
                for label, entry in sorted(STATS.items())
            },
            "gui_calls": {
                label: entry["calls"] for label, entry in sorted(STATS.items())
            },
            "gui_max_ms": {
                label: round(entry["max_ms"], 3)
                for label, entry in sorted(STATS.items())
            },
        },
    }


if __name__ == "__main__":
    raise SystemExit(main())
