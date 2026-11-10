"""Opt-in frame-copy and frame-ownership audit of the formal Program Preview.

This harness opens the **formal Workspace composition** (the same
``WorkspaceWindow`` the ``movix`` entry point builds), opens a Project that
references real media, and drives the real Program Monitor controls: play,
pause, discrete seeks, continuous scrubbing, the preview quality tiers, window
maximization, the proxy takeover and tab close/switch. During each phase the
production frame-ownership ledger records which stage of

    native decode -> native compositor -> PyO3 delivery -> Python frame
    -> QImage -> QPixmap -> monitor paint

really copied pixels, how many bytes it moved, how long it took and what the
product still retained afterwards.

It is a diagnostic, not a product path: nothing in ``src/`` imports it, no
threshold is encoded and it must not be added to default pytest. Every number
is a measurement of this machine, this media and this build; a run offscreen is
**not** physical present, DPI, RHI, GPU or audio evidence.

Example (Windows, repository root)::

    python tests/tools/preview_frame_copy_audit/main.py \
        --media "C:\\Users\\me\\Videos\\clip.mp4"

The default report is written to
``tests/.tmp/frame-ownership-audit/audit.json``: disposable task data, never a
fixture.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
import json
import os
from pathlib import Path
import statistics
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[3]
for extra in (REPO_ROOT / "src", REPO_ROOT):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

DEFAULT_MEDIA = Path(r"C:\Users\xin\Videos\屏幕录制 2026-11-01 135759.mp4")
TASK_ROOT = REPO_ROOT / "tests" / ".tmp" / "frame-ownership-audit"
DEFAULT_REPORT = TASK_ROOT / "audit.json"
DEFAULT_CANVAS = (1_920, 1_080)
DEFAULT_EDIT_RATE = (30, 1)


def _prepare_environment() -> None:
    """Keep every temporary file of this run inside this task's directory."""

    for name, child in (
        ("TMP", "os-temp"),
        ("TEMP", "os-temp"),
        ("TMPDIR", "os-temp"),
        ("PYTHONPYCACHEPREFIX", "pycache"),
        ("MOVIX_PROXY_DIR", "proxies"),
    ):
        target = TASK_ROOT / child
        target.mkdir(parents=True, exist_ok=True)
        os.environ[name] = str(target)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _build_project(media: Path, *, seconds: float) -> Path:
    """Write one admitted Project that references the real media file."""

    from movix.app.placement import placement_video_transform
    from movix.core import (
        Clip,
        ClipCompositing,
        ColorInterpretationOrigin,
        ColorMatrix,
        ColorMetadataField,
        ColorPrimaries,
        ColorRange,
        ColorTransfer,
        FrameRate,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        ProgramCanvas,
        ProgramSettings,
        Project,
        StreamKind,
        Time,
        TimeRange,
        TrackKind,
        VideoColorInterpretation,
    )
    from movix.media import (
        CadenceProbeMode,
        adapt_probe_to_expected_media_baseline,
        import_probed_asset,
        probe_local_media,
    )
    from tests.ui.support.composite import video_element

    stat = media.stat()
    probe = probe_local_media(
        media,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    stream = next(
        value for value in probe.streams if value.kind is StreamKind.VIDEO
    )
    project = Project.create(
        name="Preview frame-copy audit",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(*DEFAULT_EDIT_RATE),
            ProgramCanvas(
                DEFAULT_CANVAS[0],
                DEFAULT_CANVAS[1],
                Fraction(1, 1),
            ),
        ),
    )
    flavor = (
        MediaPathFlavor.WINDOWS
        if os.name == "nt"
        else MediaPathFlavor.POSIX
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-frame-copy-audit",
        name=media.name,
        semantic_media_target=LocalSemanticMediaTarget(
            flavor,
            str(media.resolve()).replace("\\", "/"),
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=f"{stat.st_dev}:{stat.st_ino}",
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={stream.container_stream_index: "video-audit"},
        confirmed_stream_ids=("video-audit",),
    )
    project.set_color_interpretation(
        VideoColorInterpretation(
            asset_id=asset.id,
            stream_id="video-audit",
            primaries=ColorPrimaries.BT709,
            transfer=ColorTransfer.BT709,
            matrix=ColorMatrix.BT709,
            range=ColorRange.LIMITED,
            origin=ColorInterpretationOrigin.CONFIRMED,
            confirmed_fields=(
                ColorMetadataField.PRIMARIES,
                ColorMetadataField.TRANSFER,
                ColorMetadataField.MATRIX,
                ColorMetadataField.RANGE,
            ),
            source_size_bytes=stat.st_size,
            source_modified_time_ns=stat.st_mtime_ns,
        )
    )
    video_stream = next(
        value for value in asset.streams if value.id == "video-audit"
    )
    transform = placement_video_transform(
        canvas=project.sequence.program_settings.canvas,
        asset=asset,
        stream=video_stream,
        observation=probe,
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("v1")
    editor.insert_clip(
        "v1",
        Clip(
            id="clip-audit",
            name="clip-audit",
            timeline_range=TimeRange(
                Time.zero(),
                Time.seconds(Fraction(seconds)),
            ),
            elements=(
                video_element(
                    "clip-audit-video",
                    asset.id,
                    "video-audit",
                    duration=Time.seconds(Fraction(seconds)),
                ),
            ),
            primary_element_id="clip-audit-video",
            compositing=ClipCompositing(transform=transform),
        ),
    )
    target = TASK_ROOT / "audit_project.movix.json"
    project.save_json(target)
    return target


class _Run:
    """One Workspace window plus the ledger drains of every phase."""

    def __init__(
        self,
        project_file: Path,
        *,
        window_size: tuple[int, int],
    ) -> None:
        from PySide6.QtWidgets import QApplication

        from movix.app import enable_preview_frame_ledger
        from movix.ui.qt import WorkspaceWindow

        from tests.ui.support.semantic import WorkspaceDriver

        self.application = QApplication.instance() or QApplication([])
        self.ledger = enable_preview_frame_ledger()
        self.window = WorkspaceWindow()
        self.window.resize(*window_size)
        self.window.show()
        self.driver = WorkspaceDriver(
            self.window, application=self.application
        )
        self.driver.process_events()
        self.window.open_project(project_file)
        self.driver.process_events()
        self.monitor = self.driver.preview()
        self.driver.wait_for(
            lambda: self.monitor.has_preview_image(),
            description="initial accepted Program frame",
            timeout_ms=120_000,
        )
        self.runtime = self.window._current_runtime()
        self.coordinator = self.runtime.preview_runtime.coordinator
        self.phases: list[dict[str, object]] = []

    # -- phase plumbing ----------------------------------------------------
    def phase(self, name: str, action, *, note: str = "") -> dict[str, object]:
        from tests.tools.preview_frame_copy_audit.evidence import (
            buffer_tokens,
            reduce_phase,
        )

        self.ledger.reset()
        started = time.perf_counter()
        cadence = _FrameCadence(self)
        action(cadence)
        window = time.perf_counter() - started
        snapshot = self.ledger.snapshot()
        frames = int(dict(snapshot.events).get("accepted", 0))
        report = reduce_phase(
            name,
            snapshot,
            window_seconds=window,
            frames=frames,
        )
        phase = _phase_payload(report)
        phase["note"] = note
        phase["decode_sources"] = sorted(
            {
                record.identity.decode_source_kind
                for record in snapshot.records
                if getattr(record, "identity", None) is not None
                and record.identity.decode_source_kind
            }
        )
        phase["distinct_buffers"] = len(buffer_tokens(snapshot))
        rect = self.monitor.root._preview_label.canvas_rect()
        phase["monitor"] = {
            "canvas_rect": [rect.width(), rect.height()],
            "device_pixel_ratio": round(
                self.monitor.root._preview_label.devicePixelRatioF(), 4
            ),
            "raster_scale": (
                str(self.coordinator.state.video_request.raster_scale)
                if self.coordinator.state.video_request is not None
                else ""
            ),
            "window": [
                self.window.width(),
                self.window.height(),
            ],
            "maximized": self.window.isMaximized(),
        }
        phase["accepted_cadence"] = cadence.summary()
        phase["first_frame_latency_ms"] = cadence.first_latency_ms
        seek_latencies = getattr(self, "seek_latencies_ms", None)
        if seek_latencies is not None:
            phase["seek_first_frame_ms"] = seek_latencies
            self.seek_latencies_ms = None
        self.phases.append(phase)
        print(json.dumps({name: phase}, indent=2), flush=True)
        return phase

    # -- real user actions -------------------------------------------------
    def play(self) -> None:
        self.monitor.click_play()
        self.driver.process_events()

    def pause(self) -> None:
        self.monitor.click_pause()
        self.driver.process_events()

    def seek(self, position: float) -> float:
        """Seek through the real playhead control; return the frame wait."""

        from movix.core import Time

        target = Time.seconds(Fraction(position).limit_denominator(1_000))
        started = time.perf_counter()
        self.monitor.seek_to_time(target)
        _pump_until(
            self,
            lambda: self._shows_position(target),
            timeout=15.0,
        )
        return (time.perf_counter() - started) * 1_000.0

    def _shows_position(self, target) -> bool:
        frame = self.monitor.root.qt_av_frame
        return frame is not None and frame.request.timeline_time == target

    def scrub(self, *, moves: int, span: float) -> None:
        """Drag the real playhead continuously, the way a user scrubs."""

        for index in range(moves):
            fraction = 0.05 + span * (index / max(1, moves - 1))
            self.monitor.drag_playhead_fraction(min(0.95, fraction))
            _pump(self, 0.03)
        _pump(self, 0.5)

    def select_quality(self, value: str, *, expected) -> None:
        self.monitor.select_preview_quality(value)
        self.driver.wait_for(
            lambda: self.monitor.displayed_frame_size() == expected,
            description=f"{value} accepted frame",
            timeout_ms=30_000,
        )

    def wait_for_proxy(self, *, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            frame = self.monitor.root.qt_av_frame
            if frame is not None and any(
                source.kind.value == "proxy"
                for source in frame.frame.decode_sources
            ):
                return True
            _pump(self, 0.25)
        return False

    def close(self) -> None:
        from tests.ui.support import close_workspace_preview_runtimes

        close_workspace_preview_runtimes(self.window)
        self.window.close()
        self.driver.process_events()


class _FrameCadence:
    """Sample accepted-frame identities while a phase really runs."""

    def __init__(self, run: _Run) -> None:
        self.run = run
        self.identities: set[object] = set()
        self.times: list[float] = []
        self.first_at: float | None = None
        self.started = time.perf_counter()

    def sample(self) -> None:
        frame = self.run.monitor.root.qt_av_frame
        if frame is None:
            return
        key = (
            frame.frame.generation,
            frame.frame.presentation_time,
            frame.frame.raster_scale,
        )
        if key in self.identities:
            return
        self.identities.add(key)
        now = time.perf_counter()
        self.times.append(now)
        if self.first_at is None:
            self.first_at = now

    def summary(self) -> dict[str, object] | None:
        from tests.tools.preview_frame_copy_audit.evidence import intervals_ms

        result = intervals_ms(self.times)
        if result is None:
            return None
        result["frames"] = len(self.times)
        return result

    @property
    def first_latency_ms(self) -> float | None:
        if self.first_at is None:
            return None
        return round((self.first_at - self.started) * 1_000.0, 3)


def _pump(
    run: _Run,
    seconds: float,
    cadence: "_FrameCadence | None" = None,
) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        run.driver.process_events()
        if cadence is not None:
            cadence.sample()
        time.sleep(0.004)


def _pump_until(run: _Run, predicate, *, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run.driver.process_events()
        if predicate():
            return True
        time.sleep(0.004)
    return bool(predicate())


def _phase_payload(report) -> dict[str, object]:
    from tests.tools.preview_frame_copy_audit.evidence import (
        fractions_of_copy_budget,
    )

    return {
        "window_seconds": report.window_seconds,
        "frames": report.frames,
        "copies_per_frame": report.copies_per_frame,
        "copy_bytes_per_frame": report.copy_bytes_per_frame,
        "copy_bytes_per_second": report.copy_bytes_per_second,
        "allocations_per_second": report.allocations_per_second,
        "copied_ms_per_frame": report.copied_ms_per_frame,
        "copy_share": fractions_of_copy_budget(report),
        "stages": list(report.stages),
        "retained": report.retained,
        "peak_retained_bytes": report.peak_retained_bytes,
        "events": report.events,
    }


def _run_phases(run: _Run, *, phases: set[str], proxy_timeout: float) -> None:
    if "playback" in phases:
        run.phase(
            "playback_normal_window",
            lambda cadence: _play_phase(run, cadence, 6.0),
            note="normal window, automatic tier, continuous playback",
        )
    if "seek" in phases:
        run.phase("seek_first_frame", lambda _cadence: _seek_phase(run))
    if "scrub" in phases:
        run.phase(
            "continuous_scrub",
            lambda _cadence: run.scrub(moves=24, span=0.85),
        )
    if "half" in phases:
        run.select_quality("half", expected=(960, 540))
        run.phase(
            "playback_half_tier",
            lambda cadence: _play_phase(run, cadence, 6.0),
            note="manual 1/2 tier",
        )
    if "quarter" in phases:
        run.select_quality("quarter", expected=(480, 270))
        run.phase(
            "playback_quarter_tier",
            lambda cadence: _play_phase(run, cadence, 6.0),
            note="manual 1/4 tier",
        )
    if "full" in phases:
        run.select_quality("full", expected=DEFAULT_CANVAS)
        run.phase(
            "playback_full_tier",
            lambda cadence: _play_phase(run, cadence, 6.0),
            note="manual full tier on the Program canvas",
        )
    if "maximized" in phases:
        run.window.showMaximized()
        run.driver.process_events()
        _pump(run, 1.0)
        run.phase(
            "playback_maximized_window",
            lambda cadence: _play_phase(run, cadence, 6.0),
            note="maximized window, automatic tier",
        )
        run.window.showNormal()
        run.driver.process_events()
        _pump(run, 0.5)
    if "proxy" in phases:
        if run.wait_for_proxy(timeout=proxy_timeout):
            run.phase(
                "playback_proxy_ready",
                lambda cadence: _play_phase(run, cadence, 6.0),
                note="READY proxy answered the same demands",
            )
        else:
            run.phases.append(
                {
                    "phase": "playback_proxy_ready",
                    "skipped": "no READY proxy within the timeout",
                }
            )


def _play_pause_toggle(run: _Run, *, playing: bool) -> None:
    if playing:
        run.play()
    else:
        run.pause()


def _play_phase(run: _Run, cadence: _FrameCadence, seconds: float) -> None:
    # Every playback phase starts from the same real Program instant, so the
    # tier and window comparison is not measuring a Clip that already ended.
    run.seek(0.5)
    _pump(run, 0.3)
    _play_pause_toggle(run, playing=True)
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        run.driver.process_events()
        cadence.sample()
        time.sleep(0.004)
    _play_pause_toggle(run, playing=False)
    _pump(run, 0.4, cadence)


def _seek_phase(run: _Run) -> None:
    """Discrete seeks: one new generation, then the first accepted frame."""

    latencies = []
    for position in (1.0, 4.5, 2.0, 6.5, 3.0, 8.0):
        latencies.append(run.seek(position))
        _pump(run, 0.15)
    if latencies:
        ordered = sorted(latencies)
        run.seek_latencies_ms = {
            "p50": round(statistics.median(ordered), 3),
            "p95": round(ordered[max(0, int(len(ordered) * 0.95) - 1)], 3),
            "max": round(ordered[-1], 3),
            "n": len(ordered),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, default=DEFAULT_MEDIA)
    parser.add_argument("--seconds", type=float, default=20.0)
    parser.add_argument("--window", default="1920x1080")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--phases",
        default="playback,seek,scrub,half,quarter,maximized,proxy",
        help="comma-separated phase selection",
    )
    parser.add_argument("--proxy-timeout", type=float, default=240.0)
    args = parser.parse_args()

    _prepare_environment()
    if not args.media.is_file():
        raise SystemExit(f"media file not found: {args.media}")
    width, height = (int(value) for value in args.window.lower().split("x"))
    project_file = _build_project(args.media, seconds=args.seconds)
    run = _Run(project_file, window_size=(width, height))
    try:
        _run_phases(
            run,
            phases={value for value in args.phases.split(",") if value},
            proxy_timeout=args.proxy_timeout,
        )
    finally:
        run.close()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(
        json.dumps(
            {
                "media": str(args.media),
                "window": [width, height],
                "canvas": list(DEFAULT_CANVAS),
                "scope": (
                    "formal Workspace composition driven offscreen via the "
                    "real semantic Driver; production executor, Qt bridge, "
                    "monitor widgets and the frame-ownership ledger. Not "
                    "physical present, DPI, RHI, GPU or audio evidence."
                ),
                "phases": run.phases,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"report: {args.report}", flush=True)


if __name__ == "__main__":
    main()
