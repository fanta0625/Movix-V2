from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from movix.app import (
    AVPreviewCoordinator,
    AVPreviewState,
    LinkedAVBootstrapRequest,
    MonotonicPlaybackClock,
    PlaybackError,
    PlaybackPortFailure,
    ProjectStorageError,
    TimelineEditCoordinator,
    TimelineEditResult,
    bootstrap_linked_av_project,
    has_future_linked_preview_audio,
)
from movix.core import CoreError, FrameRate, Project, Time, TimeRange
from movix.export import (
    ExportCoordinator,
    LIBX264_REFERENCE_V1,
    PyAVExportBackend,
    STANDARD_H264_SDR_V2,
    SourceRevisionContext,
)
from movix.media import MediaError
from movix.ui import (
    DeleteClipIntent,
    MoveClipIntent,
    SplitClipIntent,
    TrimClipEndIntent,
    TrimClipStartIntent,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Open a Movix Project JSON file in the Qt timeline viewer.",
    )
    parser.add_argument(
        "project_json",
        nargs="?",
        type=Path,
        help=(
            "Project JSON path. A missing path or empty file is initialized with a "
            "demo project; if omitted, a demo project is generated in memory."
        ),
    )
    parser.add_argument(
        "--bootstrap-media",
        type=Path,
        help="Create a linked A/V Project from this local media before opening Qt.",
    )
    parser.add_argument(
        "--video-stream-index",
        type=int,
        help="Explicit global container index for the linked video stream.",
    )
    parser.add_argument(
        "--audio-stream-index",
        type=int,
        help="Explicit global container index for the linked audio stream.",
    )
    parser.add_argument(
        "--asset-start",
        default="0",
        help="Linked Asset presentation start in seconds. Defaults to 0.",
    )
    parser.add_argument(
        "--asset-duration",
        default="1",
        help="Linked duration in seconds. Defaults to 1.",
    )
    parser.add_argument(
        "--edit-rate",
        default="25/1",
        help="Timeline edit rate as numerator/denominator. Defaults to 25/1.",
    )
    parser.add_argument(
        "--overwrite-project",
        action="store_true",
        help="Allow a successful bootstrap to atomically replace the target Project.",
    )
    parser.add_argument(
        "--exit-after-ms",
        type=int,
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--timeline-id",
        help="Timeline ID to display. Defaults to the project's main timeline.",
    )
    parser.add_argument(
        "--pixels-per-second",
        type=int,
        default=100,
        help="Horizontal timeline scale. Defaults to 100.",
    )
    parser.add_argument(
        "--tick-interval",
        default="1",
        help="Time ruler tick interval in seconds. Defaults to 1.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        if args.bootstrap_media is not None:
            if args.project_json is None:
                raise ValueError("project_json is required with --bootstrap-media")
            if args.video_stream_index is None or args.audio_stream_index is None:
                raise ValueError(
                    "--video-stream-index and --audio-stream-index are required "
                    "with --bootstrap-media"
                )
            bootstrap_result = bootstrap_linked_av_project(
                LinkedAVBootstrapRequest(
                    project_json_path=args.project_json,
                    media_path=args.bootstrap_media,
                    asset_source_range=TimeRange(
                        start=Time.seconds(args.asset_start),
                        duration=Time.seconds(args.asset_duration),
                    ),
                    video_container_stream_index=args.video_stream_index,
                    audio_container_stream_index=args.audio_stream_index,
                    edit_rate=_parse_frame_rate(args.edit_rate),
                    overwrite_existing=args.overwrite_project,
                )
            )
            if bootstrap_result is None:
                return 0
            project = bootstrap_result.coordinator.project
        else:
            project = _load_project(args.project_json)
        project.validate()
    except CoreError as error:
        print(_format_core_error("Project JSON load failed", error), file=sys.stderr)
        return 2
    except ProjectStorageError as error:
        print(
            f"Project storage failed: {error.code.value} "
            f"[{error.phase.value}]: {error}",
            file=sys.stderr,
        )
        return 2
    except OSError as error:
        print(f"Project JSON initialization failed: {error}", file=sys.stderr)
        return 2
    except (MediaError, ValueError) as error:
        code = f"{error.code}: " if isinstance(error, MediaError) else ""
        print(f"Project bootstrap failed: {code}{error}", file=sys.stderr)
        return 2

    timeline_id = args.timeline_id or project.main_timeline_id
    if timeline_id is None:
        print("Project has no main timeline. Pass --timeline-id.", file=sys.stderr)
        return 2
    timeline = project.get_timeline(timeline_id)
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QKeySequence, QShortcut
        from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
        from movix.ui.qt import (
            PyAVAudioDecoderAdapter,
            PyAVVideoDecoderAdapter,
            QtAudioDeviceAdapter,
            QtAVPreviewController,
            QtExportController,
            ExportPanel,
            ReferencePreviewPanel,
            TimelineView,
        )
    except ModuleNotFoundError as error:
        if error.name == "PySide6":
            print(
                "PySide6 is not installed. Install PySide6 to run the Qt timeline viewer.",
                file=sys.stderr,
            )
            return 2
        raise

    app = QApplication.instance() or QApplication(sys.argv)
    window = QWidget()
    project_directory = (
        args.project_json.resolve().parent
        if args.project_json is not None
        else Path.cwd()
    )
    video_decoder = PyAVVideoDecoderAdapter(
        window,
        project_directory=project_directory,
    )
    audio_decoder = None
    audio_device = None
    startup_audio_error: PlaybackPortFailure | None = None
    if has_future_linked_preview_audio(project, timeline_id):
        audio_decoder = PyAVAudioDecoderAdapter(
            window,
            project_directory=project_directory,
        )
        try:
            audio_device = QtAudioDeviceAdapter(window)
        except PlaybackPortFailure as error:
            startup_audio_error = error

    av_preview = AVPreviewCoordinator(
        project=project,
        timeline_id=timeline_id,
        clock=MonotonicPlaybackClock(),
        audio_device=audio_device,
        audio_decoder=audio_decoder,
        video_decoder=video_decoder,
    )
    coordinator = TimelineEditCoordinator(
        project=project,
        timeline_id=timeline_id,
        pixels_per_second=args.pixels_per_second,
        tick_interval=Time.seconds(args.tick_interval),
        project_json_path=args.project_json,
        av_preview=av_preview,
    )
    view_model = coordinator.build_view_model()
    preview_panel = ReferencePreviewPanel(window)
    export_panel = ExportPanel(window)
    view = TimelineView(view_model, window)
    layout = QVBoxLayout(window)
    layout.addWidget(preview_panel)
    layout.addWidget(export_panel)
    layout.addWidget(view, 1)

    def configure_preview_timeline() -> None:
        current_timeline = project.get_timeline(timeline_id)
        preview_panel.configure_timeline(
            edit_rate=current_timeline.edit_rate,
            duration=current_timeline.duration,
        )

    configure_preview_timeline()
    preview_controller = QtAVPreviewController(
        coordinator=av_preview,
        panel=preview_panel,
        audio_decoder=audio_decoder,
        video_decoder=video_decoder,
        audio_device=audio_device,
        parent=window,
    )
    if startup_audio_error is not None:
        preview_controller.accept_error(
            PlaybackError(
                generation=av_preview.state.generation,
                device_epoch=av_preview.state.device_epoch,
                kind=startup_audio_error.kind,
                code=startup_audio_error.code,
                message=startup_audio_error.message,
            )
        )

    export_coordinator = ExportCoordinator(
        project=project,
        timeline_id=timeline_id,
        backend=PyAVExportBackend(),
        profile_family=STANDARD_H264_SDR_V2,
        provider_variant=LIBX264_REFERENCE_V1,
        source_context=SourceRevisionContext(
            str(args.project_json.resolve().parent)
            if args.project_json is not None
            else None
        ),
    )
    export_controller = QtExportController(
        coordinator=export_coordinator,
        panel=export_panel,
        parent=window,
    )

    def update_window_title() -> None:
        dirty_marker = " *" if coordinator.is_dirty else ""
        window.setWindowTitle(f"{project.name} - {timeline.name}{dirty_marker}")

    def display_edit_preview(result: TimelineEditResult) -> None:
        if result.av_preview_state is None:
            raise RuntimeError("Formal Qt editing requires AVPreviewCoordinator state")
        preview_controller.display_state(result.av_preview_state)

    def apply_move_intent(intent: MoveClipIntent) -> None:
        result = coordinator.apply_move_intent(intent)
        view.set_view_model(result.view_model)
        configure_preview_timeline()
        display_edit_preview(result)
        try:
            view.timeline_scene.select_clip(intent.clip_id)
        except ValueError:
            pass
        update_window_title()
        if not result.accepted and result.error is not None:
            print(
                f"Move rejected: {result.error.code.value}: {result.error.message}",
                file=sys.stderr,
            )

    def apply_trim_start_intent(intent: TrimClipStartIntent) -> None:
        result = coordinator.apply_trim_start_intent(intent)
        _refresh_after_edit(intent.clip_id, result, "Trim start")

    def apply_trim_end_intent(intent: TrimClipEndIntent) -> None:
        result = coordinator.apply_trim_end_intent(intent)
        _refresh_after_edit(intent.clip_id, result, "Trim end")

    def apply_delete_intent(intent: DeleteClipIntent) -> None:
        result = coordinator.apply_delete_intent(intent)
        view.set_view_model(result.view_model)
        configure_preview_timeline()
        display_edit_preview(result)
        if not result.accepted:
            try:
                view.timeline_scene.select_clip(intent.clip_id)
            except ValueError:
                pass
        update_window_title()
        if not result.accepted and result.error is not None:
            print(
                f"Delete rejected: {_format_edit_error(result.error)}",
                file=sys.stderr,
            )

    def apply_split_intent(intent: SplitClipIntent) -> None:
        result = coordinator.apply_split_intent(intent)
        _refresh_after_edit(intent.clip_id, result, "Split")

    def _refresh_after_edit(
        clip_id: str | None,
        result: TimelineEditResult,
        operation: str,
    ) -> None:
        view.set_view_model(result.view_model)
        configure_preview_timeline()
        display_edit_preview(result)
        if clip_id is not None:
            try:
                view.timeline_scene.select_clip(clip_id)
            except ValueError:
                pass
        update_window_title()
        if not result.accepted and result.error is not None:
            print(
                f"{operation} rejected: {_format_edit_error(result.error)}",
                file=sys.stderr,
            )

    def undo() -> None:
        selected_clip_id = view.timeline_scene.selected_clip_id
        _refresh_after_edit(selected_clip_id, coordinator.undo(), "Undo")

    def redo() -> None:
        selected_clip_id = view.timeline_scene.selected_clip_id
        _refresh_after_edit(selected_clip_id, coordinator.redo(), "Redo")

    def save_project() -> None:
        if not coordinator.can_save:
            print(
                "Save skipped: no Project JSON path. Open a file to enable Ctrl+S.",
                file=sys.stderr,
            )
            return
        try:
            path = coordinator.save_project()
        except OSError as error:
            print(f"Save failed: {error}", file=sys.stderr)
            return
        update_window_title()
        print(f"Saved Project JSON: {path}")

    view.timeline_scene.move_intent_created.connect(apply_move_intent)
    view.timeline_scene.trim_start_intent_created.connect(apply_trim_start_intent)
    view.timeline_scene.trim_end_intent_created.connect(apply_trim_end_intent)
    view.delete_intent_created.connect(apply_delete_intent)
    view.split_intent_created.connect(apply_split_intent)
    save_shortcut = QShortcut(QKeySequence.StandardKey.Save, window)
    save_shortcut.activated.connect(save_project)
    undo_shortcut = QShortcut(QKeySequence("Ctrl+Z"), window)
    undo_shortcut.activated.connect(undo)
    redo_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Z"), window)
    redo_shortcut.activated.connect(redo)
    split_shortcut = QShortcut(QKeySequence("Ctrl+B"), window)
    split_shortcut.activated.connect(
        lambda: view.request_split(_formal_split_time(av_preview.state))
    )
    window._movix_save_shortcut = save_shortcut  # type: ignore[attr-defined]
    window._movix_undo_shortcut = undo_shortcut  # type: ignore[attr-defined]
    window._movix_redo_shortcut = redo_shortcut  # type: ignore[attr-defined]
    window._movix_split_shortcut = split_shortcut  # type: ignore[attr-defined]

    def shutdown_desktop_workers() -> None:
        export_controller.close()
        preview_controller.close()

    app.aboutToQuit.connect(shutdown_desktop_workers)
    window._movix_export_controller = export_controller  # type: ignore[attr-defined]
    update_window_title()
    window.resize(1100, 850)
    window.show()
    if args.exit_after_ms is not None:
        QTimer.singleShot(max(0, args.exit_after_ms), app.quit)
    return int(app.exec())


def _load_project(path: Path | None) -> Project:
    if path is None:
        return _build_demo_project()

    if path.exists() and not path.is_file():
        raise OSError(f"Project JSON path is not a file: {path}")
    if not path.exists() or path.stat().st_size == 0:
        path.parent.mkdir(parents=True, exist_ok=True)
        project = _build_demo_project()
        project.save_json(path)
        print(f"Initialized Project JSON: {path}")
        return project

    return Project.load_json(path)


def _build_demo_project() -> Project:
    from movix.compiler import compile_simple_plan

    from simple_plan_to_project import build_demo_plan

    return compile_simple_plan(build_demo_plan())


def _parse_frame_rate(value: str) -> FrameRate:
    try:
        numerator_text, denominator_text = value.split("/", 1)
        return FrameRate(int(numerator_text), int(denominator_text))
    except (TypeError, ValueError) as error:
        raise ValueError("edit rate must use numerator/denominator") from error


def _formal_split_time(state: AVPreviewState) -> Time:
    """Use the app-owned frame-aligned video time for a pure split intent."""
    if not isinstance(state, AVPreviewState):
        raise TypeError("state must be an AVPreviewState")
    return state.video_time


def _format_edit_error(error: CoreError | object) -> str:
    code = error.code.value if isinstance(error, CoreError) else error.code
    return f"{code}: {error.message}"

def _format_core_error(prefix: str, error: CoreError) -> str:
    message = f"{prefix}: {error.code.value}: {error.message}"
    if error.path is not None:
        message = f"{message} ({error.path})"
    return message


if __name__ == "__main__":
    raise SystemExit(main())
