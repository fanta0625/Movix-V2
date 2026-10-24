"""Private application-owned binding for the Project recovery directory.

The product derives its recovery directory from the deployment rules. This
module mirrors the existing workspace-layout-preferences pattern: the
composition root and the UI test boundary bind one explicit directory on the
QApplication instance, so a test can never write into the user's real recovery
data and the production default is never taken from the working directory.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication

from movix.app import default_project_recovery_root

_BINDING_KEY = "movix-project-recovery-root"


def _bind_project_recovery_root(
    application: QCoreApplication,
    root: Path,
) -> None:
    """Bind one explicit recovery directory for this application instance."""
    if not isinstance(root, Path) or not root.is_absolute():
        raise ValueError("recovery root must be an absolute Path")
    application.setProperty(_BINDING_KEY, str(root))


def _unbind_project_recovery_root(application: QCoreApplication) -> None:
    application.setProperty(_BINDING_KEY, None)


def _project_recovery_root(application: QCoreApplication | None) -> Path:
    """Return the bound recovery directory, or the product default."""
    if application is not None:
        bound = application.property(_BINDING_KEY)
        if isinstance(bound, str) and bound:
            return Path(bound)
    return default_project_recovery_root()


__all__: list[str] = []
