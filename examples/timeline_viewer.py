from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from movix.app import TimelineEditCoordinator, TimelineEditResult
from movix.core import CoreError, Project, Time
from movix.ui import (
    DeleteClipIntent,
    MoveClipIntent,
    PreviewError,
    PreviewFrame,
    PreviewState,
    PreviewStatus,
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
    parser.add_argument(
        "--fake-media",
        action="store_true",
        help="Use the v0.8.2 fake media adapter instead of decoding local video.",
    )
    parser.add_argument(
        "--fake-error",
        action="store_true",
        help="Use the fake adapter and return an error for every content request.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        project = _load_project(args.project_json)
        project.validate()
    except CoreError as error:
        print(_format_core_error("Project JSON load failed", error), file=sys.stderr)
        return 2
    except OSError as error:
        print(f"Project JSON initialization failed: {error}", file=sys.stderr)
        return 2

    timeline_id = args.timeline_id or project.main_timeline_id
    if timeline_id is None:
        print("Project has no main timeline. Pass --timeline-id.", file=sys.stderr)
        return 2
    timeline = project.get_timeline(timeline_id)
    coordinator = TimelineEditCoordinator(
        project=project,
        timeline_id=timeline_id,
        pixels_per_second=args.pixels_per_second,
        tick_interval=Time.seconds(args.tick_interval),
        project_json_path=args.project_json,
    )
    view_model = coordinator.build_view_model()

    try:
        from PySide6.QtGui import QKeySequence, QShortcut
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
        from movix.ui.qt import (
            FakeMediaAdapter,
            QtPreviewFrame,
            RealMediaAdapter,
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
    preview_panel = ReferencePreviewPanel(window)
    view = TimelineView(view_model, window)
    layout = QVBoxLayout(window)
    layout.addWidget(preview_panel)
    layout.addWidget(view, 1)
    if args.fake_media or args.fake_error:
        media_adapter = FakeMediaAdapter(
            window,
            auto_error=args.fake_error,
        )
    else:
        project_directory = (
            args.project_json.resolve().parent
            if args.project_json is not None
            else Path.cwd()
        )
        media_adapter = RealMediaAdapter(
            window,
            project_directory=project_directory,
        )
    playback_timer = QTimer(window)
    playback_timer.setInterval(
        max(1, 1000 * timeline.edit_rate.denominator // timeline.edit_rate.numerator)
    )

    def configure_preview_timeline() -> None:
        current_timeline = project.get_timeline(timeline_id)
        preview_panel.configure_timeline(
            edit_rate=current_timeline.edit_rate,
            duration=current_timeline.duration,
        )

    def display_preview_state(state: PreviewState) -> None:
        preview_panel.set_preview_state(state)
        if state.status == PreviewStatus.LOADING and state.request is not None:
            media_adapter.request(state.request)
        else:
            media_adapter.clear()
        if not state.is_playing:
            playback_timer.stop()

    def accept_fake_frame(frame: PreviewFrame) -> None:
        display_preview_state(coordinator.preview.accept_frame(frame))

    def accept_real_frame(frame: QtPreviewFrame) -> None:
        state = coordinator.preview.accept_frame(frame.to_preview_frame())
        display_preview_state(state)
        preview_panel.set_preview_frame(frame)

    def accept_fake_error(error: PreviewError) -> None:
        display_preview_state(coordinator.preview.accept_error(error))

    def play() -> None:
        state = coordinator.preview.play()
        display_preview_state(state)
        if state.is_playing:
            playback_timer.start()

    def pause() -> None:
        display_preview_state(coordinator.preview.pause())

    def seek(at: Time) -> None:
        display_preview_state(coordinator.preview.seek(at))

    def advance() -> None:
        display_preview_state(coordinator.preview.advance())

    def update_window_title() -> None:
        dirty_marker = " *" if coordinator.is_dirty else ""
        window.setWindowTitle(f"{project.name} - {timeline.name}{dirty_marker}")

    def apply_move_intent(intent: MoveClipIntent) -> None:
        result = coordinator.apply_move_intent(intent)
        view.set_view_model(result.view_model)
        configure_preview_timeline()
        display_preview_state(result.preview_state)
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
        display_preview_state(result.preview_state)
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

    def _refresh_after_edit(
        clip_id: str | None,
        result: TimelineEditResult,
        operation: str,
    ) -> None:
        view.set_view_model(result.view_model)
        configure_preview_timeline()
        display_preview_state(result.preview_state)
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
    preview_panel.play_requested.connect(play)
    preview_panel.pause_requested.connect(pause)
    preview_panel.seek_requested.connect(seek)
    if isinstance(media_adapter, RealMediaAdapter):
        media_adapter.frame_ready.connect(accept_real_frame)
    else:
        media_adapter.frame_ready.connect(accept_fake_frame)
    media_adapter.error_ready.connect(accept_fake_error)
    playback_timer.timeout.connect(advance)
    save_shortcut = QShortcut(QKeySequence.StandardKey.Save, window)
    save_shortcut.activated.connect(save_project)
    undo_shortcut = QShortcut(QKeySequence("Ctrl+Z"), window)
    undo_shortcut.activated.connect(undo)
    redo_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Z"), window)
    redo_shortcut.activated.connect(redo)
    window._movix_save_shortcut = save_shortcut  # type: ignore[attr-defined]
    window._movix_undo_shortcut = undo_shortcut  # type: ignore[attr-defined]
    window._movix_redo_shortcut = redo_shortcut  # type: ignore[attr-defined]
    configure_preview_timeline()
    display_preview_state(coordinator.preview.state)

    def shutdown_preview() -> None:
        playback_timer.stop()
        media_adapter.close()
        coordinator.preview.close()

    app.aboutToQuit.connect(shutdown_preview)
    update_window_title()
    window.resize(1100, 850)
    window.show()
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
