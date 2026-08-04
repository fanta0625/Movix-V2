from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the native Movix v0.3 multi-tab Project editor.",
    )
    parser.add_argument(
        "project",
        nargs="?",
        type=Path,
        help=(
            "Absolute or relative .movix Project path. An absent file is created "
            "as a new v0.3 Project; an existing file is opened."
        ),
    )
    parser.add_argument("--exit-after-ms", type=int, help=argparse.SUPPRESS)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
        from movix.ui.qt import WorkspaceWindow
    except ModuleNotFoundError as error:
        if error.name == "PySide6":
            print(
                "PySide6 is not installed. Install desktop dependencies to run Movix.",
                file=sys.stderr,
            )
            return 2
        raise

    application = QApplication.instance() or QApplication(sys.argv)
    window = WorkspaceWindow()
    if args.project is not None:
        path = args.project.resolve()
        result = window.open_project(path) if path.exists() else window.new_project(path)
        if result is not None and result.status.value == "rejected":
            error = result.error
            message = getattr(error, "message", str(error))
            print(f"Project operation failed: {message}", file=sys.stderr)
            return 2
    window.show()
    if args.exit_after_ms is not None:
        QTimer.singleShot(max(0, args.exit_after_ms), application.quit)
    return int(application.exec())


if __name__ == "__main__":
    raise SystemExit(main())
