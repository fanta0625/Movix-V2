from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from movix.app import TimelineEditCoordinator
from movix.core import Project, Time
from movix.ui import MoveClipIntent


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Open a Movix Project JSON file in the Qt timeline viewer.",
    )
    parser.add_argument(
        "project_json",
        nargs="?",
        type=Path,
        help="Project JSON path. If omitted, a demo project is generated in memory.",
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
    project = _load_project(args.project_json)
    project.validate()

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
    )
    view_model = coordinator.build_view_model()

    try:
        from PySide6.QtWidgets import QApplication
        from movix.ui.qt import TimelineView
    except ModuleNotFoundError as error:
        if error.name == "PySide6":
            print(
                "PySide6 is not installed. Install PySide6 to run the Qt timeline viewer.",
                file=sys.stderr,
            )
            return 2
        raise

    app = QApplication.instance() or QApplication(sys.argv)
    view = TimelineView(view_model)

    def apply_move_intent(intent: MoveClipIntent) -> None:
        result = coordinator.apply_move_intent(intent)
        view.set_view_model(result.view_model)
        try:
            view.timeline_scene.select_clip(intent.clip_id)
        except ValueError:
            pass
        if not result.accepted and result.error is not None:
            print(
                f"Move rejected: {result.error.code.value}: {result.error.message}",
                file=sys.stderr,
            )

    view.timeline_scene.move_intent_created.connect(apply_move_intent)
    view.setWindowTitle(f"{project.name} - {timeline.name}")
    view.resize(1000, 600)
    view.show()
    return int(app.exec())


def _load_project(path: Path | None) -> Project:
    if path is not None:
        return Project.load_json(path)

    from movix.compiler import compile_simple_plan

    from simple_plan_to_project import build_demo_plan

    return compile_simple_plan(build_demo_plan())


if __name__ == "__main__":
    raise SystemExit(main())
