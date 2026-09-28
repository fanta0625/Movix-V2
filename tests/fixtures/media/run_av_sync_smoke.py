"""Run the v0.10.3 real QAudioSink technical smoke (not product UI)."""

from __future__ import annotations

import argparse
import json
import os
import platform
from fractions import Fraction
from pathlib import Path
from time import monotonic

from movix.app import (
    AVPreviewCoordinator,
    PlaybackStatus,
)
from movix.core import StreamKind, Time
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)


class _MonotonicClock:
    def __init__(self) -> None:
        self._origin = monotonic()

    @property
    def now(self) -> Time:
        return Time.seconds(str(monotonic() - self._origin))


DEFAULT_PROJECT_PATH = Path(__file__).with_name("av_sync_preview_project.movix.json")


def _load_program(
    project_path: Path,
) -> tuple[Project, ProgramEvaluationSuccess]:
    project = Project.load_json(project_path)
    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "av-sync-smoke",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    if not isinstance(program, ProgramEvaluationSuccess):
        raise RuntimeError(f"A/V smoke Program is not supported: {program!r}")
    return project, program


def validate_decoder_construction(*, project_path: Path) -> dict[str, object]:
    """Validate the current decoder boundary without opening an audio device."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from movix.ui.qt import PyAVAudioDecoderAdapter, PyAVVideoDecoderAdapter

    app = QApplication.instance() or QApplication([])
    project, program = _load_program(project_path)
    audio_decoder = PyAVAudioDecoderAdapter()
    video_decoder: PyAVVideoDecoderAdapter | None = None
    decoders_constructed = False
    try:
        video_decoder = PyAVVideoDecoderAdapter()
        decoders_constructed = True
    finally:
        try:
            if video_decoder is not None:
                video_decoder.close()
        finally:
            audio_decoder.close()
            app.processEvents()
    video_retained_tasks = (
        video_decoder.retained_tasks if video_decoder is not None else None
    )
    return {
        "mode": "validate",
        "project_id": str(project.id),
        "program_evaluated": isinstance(program, ProgramEvaluationSuccess),
        "decoders_constructed": decoders_constructed,
        "audio_decoder_retained_tasks_after_close": audio_decoder.retained_tasks,
        "video_decoder_retained_tasks_after_close": video_retained_tasks,
    }


def run_smoke(
    *,
    project_path: Path,
    start: Time,
    pause_at: Time | None,
    timeout_seconds: int,
) -> dict:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import av
    from PySide6 import __version__ as pyside_version
    from PySide6.QtCore import QEventLoop, QTimer, qVersion
    from PySide6.QtMultimedia import QMediaDevices
    from PySide6.QtWidgets import QApplication
    from movix.ui.qt import (
        PyAVAudioDecoderAdapter,
        PyAVVideoDecoderAdapter,
        QtAudioDeviceAdapter,
    )

    app = QApplication.instance() or QApplication([])
    project, program = _load_program(project_path)
    device = QtAudioDeviceAdapter()
    decoder = PyAVAudioDecoderAdapter()
    video = PyAVVideoDecoderAdapter()
    coordinator = AVPreviewCoordinator(
        program=program,
        clock=_MonotonicClock(),
        audio_device=device,
        audio_decoder=decoder,
        video_decoder=video,
        source_revisions={
            dependency.source.asset_id: 1
            for dependency in program.source_dependencies
        },
        source_pixel_aspect_ratios={
            (dependency.source.asset_id, dependency.binding.container_stream_index): Fraction(1, 1)
            for dependency in program.source_dependencies
            if dependency.source.kind is StreamKind.VIDEO
            and dependency.binding is not None
        },
    )
    decoder.pcm_buffered.connect(coordinator.accept_pcm_buffered)
    decoder.error_ready.connect(coordinator.accept_error)
    decoder.worker_finished.connect(coordinator.accept_worker_finished)
    video.frame_ready.connect(coordinator.accept_video_frame)
    video.error_ready.connect(coordinator.accept_error)
    video.worker_finished.connect(coordinator.accept_worker_finished)

    if start > Time.zero():
        coordinator.seek(start)
    coordinator.play()
    loop = QEventLoop()
    tick = QTimer()
    tick.setInterval(5)
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.setInterval(timeout_seconds * 1_000)
    report = {
        "os": platform.platform(),
        "python": platform.python_version(),
        "pyside": pyside_version,
        "qt": qVersion(),
        "pyav": av.__version__,
        "ffmpeg": {key: list(value) for key, value in av.library_versions.items()},
        "device": QMediaDevices.defaultAudioOutput().description(),
        "output_spec": {
            "sample_rate": device.output_spec.sample_rate,
            "channels": device.output_spec.channel_count,
            "sample_format": device.output_spec.sample_format.value,
        },
        "format_attempts": [
            {
                "sample_rate": value.sample_rate,
                "channels": value.channel_count,
                "sample_format": value.sample_format,
                "supported": value.supported,
            }
            for value in device.format_attempts
        ],
        "requested_buffer_bytes": device.requested_buffer_bytes,
        "actual_buffer_bytes": None,
        "max_video_skew_ms": 0.0,
        "underruns": 0,
        "hard_rebuffers": 0,
        "worker_finished_events": 0,
        "decoded_video_frames": 0,
        "flash_frames_seen": [],
        "warnings": [],
        "traceback": None,
        "boundaries_seen": [],
        "final_status": None,
        "final_position": None,
    }
    seen_diagnostics: set[str] = set()
    seen_boundaries: set[str] = set()
    pause_started = False
    pause_finished = False
    began = monotonic()

    def observe_qt_frame(result) -> None:
        report["decoded_video_frames"] += 1
        color = result.image.pixelColor(
            result.image.width() // 2,
            result.image.height() // 2,
        )
        if min(color.red(), color.green(), color.blue()) >= 240:
            marker = str(result.frame.presentation_time.to_fraction())
            if marker not in report["flash_frames_seen"]:
                report["flash_frames_seen"].append(marker)

    video.qt_frame_ready.connect(observe_qt_frame)

    def resume_after_pause() -> None:
        nonlocal pause_finished
        coordinator.play()
        pause_finished = True

    def pump() -> None:
        nonlocal pause_started
        try:
            state = coordinator.pump()
            if state.device_epoch > 0:
                state = coordinator.accept_audio_device_observation(
                    device.observation(device_epoch=state.device_epoch)
                )
            if state.frame is not None:
                skew = abs(
                    float((state.frame.presentation_time - state.position).to_fraction())
                )
                report["max_video_skew_ms"] = max(
                    report["max_video_skew_ms"],
                    skew * 1_000,
                )
            for diagnostic in state.diagnostics:
                if diagnostic in seen_diagnostics:
                    continue
                seen_diagnostics.add(diagnostic)
                if diagnostic == "audio_output_underrun":
                    report["underruns"] += 1
                elif diagnostic == "hard_video_rebuffer":
                    report["hard_rebuffers"] += 1
                elif diagnostic.endswith("_worker_finished"):
                    report["worker_finished_events"] += 1
                else:
                    report["warnings"].append(diagnostic)
            for label, boundary in (
                ("gap_start", Time.seconds(10)),
                ("gap_end", Time(262, 25)),
                ("adjacent_hard_cut", Time(512, 25)),
                ("eos", Time.seconds(30)),
            ):
                if label not in seen_boundaries and state.position >= boundary:
                    seen_boundaries.add(label)
                    report["boundaries_seen"].append(label)
            if (
                pause_at is not None
                and not pause_started
                and state.position >= pause_at
            ):
                pause_started = True
                coordinator.pause()
                QTimer.singleShot(200, resume_after_pause)
            if state.playback_status in (
                PlaybackStatus.ENDED,
                PlaybackStatus.ERROR,
                PlaybackStatus.CLOSED,
            ):
                loop.quit()
        except Exception as error:
            report["traceback"] = repr(error)
            loop.quit()

    tick.timeout.connect(pump)
    timeout.timeout.connect(loop.quit)
    tick.start()
    timeout.start()
    loop.exec()
    tick.stop()
    timeout.stop()
    state = coordinator.state
    report["elapsed_seconds"] = monotonic() - began
    report["pause_resume_completed"] = pause_finished or pause_at is None
    report["actual_buffer_bytes"] = device.actual_buffer_bytes
    report["final_status"] = state.playback_status.value
    report["final_position"] = str(state.position.to_fraction())
    if state.error is not None:
        report["error"] = {
            "kind": state.error.kind.value,
            "code": state.error.code,
            "message": state.error.message,
        }

    if state.playback_status is PlaybackStatus.ENDED:
        for frame in range(20):
            coordinator.seek(Time(frame, 25))
        report["rapid_seek_count"] = 20
    coordinator.close()
    report["retained_audio_tasks_after_close"] = decoder.retained_tasks
    report["retained_video_tasks_after_close"] = video.retained_tasks
    report["closed"] = coordinator.state.playback_status is PlaybackStatus.CLOSED
    app.processEvents()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", default="0", help="exact seconds; default 0")
    parser.add_argument("--pause-at", default="5", help="exact seconds; empty disables")
    parser.add_argument("--timeout", type=int, default=45)
    parser.add_argument(
        "--project",
        type=Path,
        default=DEFAULT_PROJECT_PATH,
        help="current v0.5 Project JSON",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="load/evaluate the Project and construct/close decoders without audio I/O",
    )
    args = parser.parse_args()
    if args.validate:
        report = validate_decoder_construction(project_path=args.project.resolve())
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    report = run_smoke(
        project_path=args.project.resolve(),
        start=Time.seconds(args.start),
        pause_at=None if args.pause_at == "" else Time.seconds(args.pause_at),
        timeout_seconds=args.timeout,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report["final_status"] == PlaybackStatus.ENDED.value else 1


if __name__ == "__main__":
    raise SystemExit(main())
