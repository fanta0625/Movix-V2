"""Package-owned Qt application entry point for Movix."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from movix.app._local_diagnostics import create_local_diagnostics_runtime
from movix.media import (
    default_media_observation_cache_root,
    default_timeline_filmstrip_cache_root,
)

from ._fatal_diagnostics import (
    _FatalDiagnosticsApplication as QApplication,
    _install_fatal_diagnostics_bridge,
)
from ._translation import _QtTranslationOwner
from ._recent_projects import (
    _RecentProjectsOwner,
    _bind_recent_projects,
    _create_recent_projects,
    _unbind_recent_projects,
)
from ._workspace_layout_preferences import (
    _WorkspaceLayoutPreferences,
    _bind_workspace_layout_preferences,
    _unbind_workspace_layout_preferences,
)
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


def _consume_bootstrap_handoff(
    bootstrap_handoff: object | None,
) -> object | None:
    if bootstrap_handoff is None:
        return None
    return bootstrap_handoff._consume()


def _create_workspace_layout_preferences() -> _WorkspaceLayoutPreferences:
    return _WorkspaceLayoutPreferences()


def _remember_recent_projects() -> _RecentProjectsOwner:
    return _create_recent_projects()


def _configure_application_identity(application: object) -> None:
    """Set the identity used by the private application settings adapter."""

    set_organization_name = getattr(application, "setOrganizationName", None)
    if callable(set_organization_name):
        set_organization_name("Movix")
    set_application_name = getattr(application, "setApplicationName", None)
    if callable(set_application_name):
        set_application_name("Movix")


def _run_application(
    args: argparse.Namespace,
    argv: Sequence[str],
    terminal_capability: object | None,
    application_version: str | None,
) -> int:
    existing = QApplication.instance()
    if existing is not None:
        return 3

    application = QApplication([sys.argv[0], *argv])
    _configure_application_identity(application)
    translation_owner = _QtTranslationOwner(application=application)
    try:
        layout_preferences = _create_workspace_layout_preferences()
        _bind_workspace_layout_preferences(application, layout_preferences)
        recent_projects = _remember_recent_projects()
        _bind_recent_projects(application, recent_projects)
        if application_version is None:
            diagnostics_runtime = create_local_diagnostics_runtime(
                _terminal_capability=terminal_capability,
            )
        else:
            diagnostics_runtime = create_local_diagnostics_runtime(
                _terminal_capability=terminal_capability,
                _application_version=application_version,
            )
    except BaseException:
        translation_owner.close()
        raise
    try:
        fatal_bridge = _install_fatal_diagnostics_bridge(
            application,
            diagnostics_runtime,
        )
    except BaseException:
        try:
            diagnostics_runtime.close()
        except BaseException:
            pass
        translation_owner.close()
        _unbind_workspace_layout_preferences(application, layout_preferences)
        _unbind_recent_projects(application, recent_projects)
        return 1
    try:
        try:
            theme_owner = _QtSemanticThemeOwner(
                application=application,
                _diagnostics_observer=(
                    diagnostics_runtime._workspace_observer()
                ),
            )
        except _ThemeStartupFailure:
            try:
                fatal_bridge.remove()
                diagnostics_runtime.close()
            finally:
                translation_owner.close()
                _unbind_workspace_layout_preferences(
                    application,
                    layout_preferences,
                )
                _unbind_recent_projects(
                    application,
                    recent_projects,
                )
            return 1
        try:
            window = WorkspaceWindow(
                _diagnostics_runtime=diagnostics_runtime,
                # The derived filmstrip cache is a product resource: the single
                # production entry injects the per-user directory, while tests
                # and tools keep it disabled unless they pass their own.
                _timeline_filmstrip_cache_directory=(
                    default_timeline_filmstrip_cache_root()
                ),
                # Verified physical observations are a derived, deletable
                # cache: a fresh process re-proves the file revision by stat
                # and only then reuses the earlier verified facts.
                _media_observation_cache_directory=(
                    default_media_observation_cache_root()
                ),
            )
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
    except BaseException as error:
        try:
            fatal_bridge._handle_exception(type(error), error.__traceback__)
        finally:
            translation_owner.close()
            _unbind_workspace_layout_preferences(
                application,
                layout_preferences,
            )
            _unbind_recent_projects(
                application,
                recent_projects,
            )
        return 1
    else:
        try:
            fatal_bridge.remove()
            diagnostics_runtime.close()
        finally:
            translation_owner.close()
            _unbind_workspace_layout_preferences(
                application,
                layout_preferences,
            )
            _unbind_recent_projects(
                application,
                recent_projects,
            )
        if window.workspace.observe().status.value != "closed":
            return 1
        return exit_code


def main(
    argv: Sequence[str] | None = None,
    *,
    _bootstrap_handoff: object | None = None,
    _application_version: str | None = None,
) -> int:
    """Run the package-owned Movix GUI application.

    ``argv`` contains user arguments and excludes the executable name. When
    omitted, the current process arguments are used.
    """

    terminal_capability = _consume_bootstrap_handoff(_bootstrap_handoff)
    arguments = sys.argv[1:] if argv is None else argv
    try:
        parsed = _parse_args(arguments)
    except _ArgumentParseExit as error:
        return error.code
    return _run_application(
        parsed,
        arguments,
        terminal_capability,
        _application_version,
    )
