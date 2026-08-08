"""Package-owned Qt application entry point for Movix."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from PySide6.QtWidgets import QApplication

from .product_shell import WorkspaceWindow
from .semantic_theme import _QtSemanticThemeOwner, _ThemeStartupFailure


class _ArgumentParseExit(Exception):
    def __init__(self, code: int) -> None:
        self.code = code


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="movix",
        description="Run the Movix multi-tab Project editor.",
    )
    parser.add_argument(
        "project",
        nargs="?",
        type=Path,
        help="Existing .movix Project to open, or a new path to create.",
    )
    try:
        return parser.parse_args(list(argv))
    except SystemExit as error:
        raise _ArgumentParseExit(int(error.code)) from None


def _run_application(args: argparse.Namespace, argv: Sequence[str]) -> int:
    existing = QApplication.instance()
    if existing is not None:
        return 3

    application = QApplication([sys.argv[0], *argv])
    try:
        theme_owner = _QtSemanticThemeOwner(application=application)
    except _ThemeStartupFailure:
        return 1
    try:
        window = WorkspaceWindow()
        window._install_semantic_theme_owner(theme_owner)
    except Exception:
        theme_owner._restore_application_visuals()
        raise

    project = args.project
    if project is not None:
        path = project.resolve()
        if path.exists():
            window.open_project(path)
        else:
            window.new_project(path)

    window.show()
    exit_code = int(application.exec())
    if window.workspace.observe().status.value != "closed":
        return 1
    return exit_code


def main(argv: Sequence[str] | None = None) -> int:
    """Run the package-owned Movix GUI application.

    ``argv`` contains user arguments and excludes the executable name. When
    omitted, the current process arguments are used.
    """

    arguments = sys.argv[1:] if argv is None else argv
    try:
        parsed = _parse_args(arguments)
    except _ArgumentParseExit as error:
        return error.code
    return _run_application(parsed, arguments)


if __name__ == "__main__":
    raise SystemExit(main())
