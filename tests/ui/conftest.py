from __future__ import annotations

import importlib.util
import os
from collections.abc import Iterator
from typing import Any

import pytest


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None


@pytest.fixture(scope="session", autouse=True)
def qt_application() -> Iterator[Any | None]:
    """Own the one QApplication wrapper for the complete UI test session."""
    if not _PYSIDE6_AVAILABLE:
        yield None
        return

    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        application = QApplication([])
    if not isinstance(application, QApplication):
        raise RuntimeError("UI tests require QApplication, not QCoreApplication")

    yield application

    _dispose_top_level_widgets(application)
    _drain_qt_events(application)


@pytest.fixture(autouse=True)
def _clean_qt_test_boundary(qt_application: Any | None) -> Iterator[None]:
    """Restore process-global Qt state and destroy test-owned widgets."""
    if qt_application is None:
        yield
        return

    palette = qt_application.palette()
    style_sheet = qt_application.styleSheet()
    yield

    _dispose_top_level_widgets(qt_application)
    _drain_qt_events(qt_application)
    qt_application.setPalette(palette)
    qt_application.setStyleSheet(style_sheet)
    _drain_qt_events(qt_application)


def _dispose_top_level_widgets(application: Any) -> None:
    for widget in tuple(application.topLevelWidgets()):
        widget.hide()
        widget.deleteLater()


def _drain_qt_events(application: Any) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    # A Hide event can request a zero-delay observer delivery, and that delivery
    # can request one successor. Drain both before and after DeferredDelete.
    for _ in range(3):
        application.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()
