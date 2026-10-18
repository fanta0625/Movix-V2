from __future__ import annotations

import importlib.util
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.ui.support import close_workspace_preview_runtimes


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
_DELETE_LATER_PATCHED = False


@pytest.fixture
def qt_render_font(qt_application: Any | None) -> Iterator[Any]:
    """Supply real glyphs when Windows offscreen has no system font backend."""
    if qt_application is None:
        pytest.skip("PySide6 is not installed")

    from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics

    registered: list[int] = []
    original_font = QFont(qt_application.font())
    font = QFont(original_font)
    try:
        if not QFontDatabase.families() and os.name == "nt":
            font_root = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
            for name in ("segoeui.ttf", "msyh.ttc"):
                font_path = font_root / name
                if not font_path.is_file():
                    continue
                font_id = QFontDatabase.addApplicationFont(str(font_path))
                if font_id >= 0:
                    registered.append(font_id)
                    families = QFontDatabase.applicationFontFamilies(font_id)
                    if families:
                        font = QFont(families[0], 9)
        metrics = QFontMetrics(font)
        if not all(metrics.inFontUcs4(ord(char)) for char in "Reset重置"):
            pytest.skip("Readable Latin/CJK render font is unavailable")
        yield font
    finally:
        for font_id in reversed(registered):
            QFontDatabase.removeApplicationFont(font_id)
        qt_application.setFont(original_font)
        _drain_qt_events(qt_application)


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

    _install_delete_later_disposer()
    try:
        yield application
    finally:
        _dispose_top_level_widgets(application)
        _drain_qt_events(application)


@pytest.fixture
def fails_on_slot_exception(
    qt_application: Any | None,
) -> Iterator[None]:
    """Fail a test when a requested Qt slot raises a swallowed exception.

    PySide6 routes an unhandled exception raised inside a slot through
    ``sys.excepthook`` and then keeps dispatching events. The production
    application installs a fatal-diagnostics bridge that terminates on the same
    exception, so a slot crash must never look like an ordinary zero-side-effect
    result in a regression test. Request this fixture from any test that drives
    a slot which must stay exception-free.
    """

    if qt_application is None:
        yield
        return

    import sys

    recorded: list[BaseException] = []
    previous = sys.excepthook

    def hook(
        exception_type: type[BaseException],
        exception: BaseException,
        traceback: object,
    ) -> None:
        recorded.append(exception)

    sys.excepthook = hook
    try:
        yield
    finally:
        sys.excepthook = previous
    if recorded:
        raise recorded[0]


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


@pytest.fixture(autouse=True)
def _isolated_workspace_layout_preferences(
    qt_application: Any | None,
    tmp_path: Any,
) -> Iterator[None]:
    """Bind workspace layout preferences to a per-test file.

    The production preference owner persists real splitter ratios under the
    user scope. A developer's saved layout must never decide whether a UI test
    passes, so every UI test reads and writes an isolated temporary scope.
    """

    if qt_application is None:
        yield
        return

    from PySide6.QtCore import QSettings

    from movix.ui.qt._workspace_layout_preferences import (
        _bind_workspace_layout_preferences,
        _unbind_workspace_layout_preferences,
        _WorkspaceLayoutPreferences,
    )

    application = qt_application
    application.setOrganizationName("Movix")
    application.setApplicationName("Movix")
    QSettings.setPath(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        str(tmp_path),
    )
    settings = QSettings(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        "Movix",
        "Movix",
    )
    preferences = _WorkspaceLayoutPreferences(_settings=settings)
    _bind_workspace_layout_preferences(application, preferences)
    try:
        yield
    finally:
        _unbind_workspace_layout_preferences(application, preferences)


def _install_delete_later_disposer() -> None:
    """Stop Preview workers whenever a test drops its Workspace window.

    A test may ``deleteLater`` a window and then keep pumping Qt events, which
    can destroy the widget tree before the autouse cleanup fixture reaches it.
    Hooking the owner method (rather than an application-wide event filter)
    keeps event dispatch untouched so timing-sensitive UI tests stay stable.
    """
    global _DELETE_LATER_PATCHED

    if _DELETE_LATER_PATCHED:
        return
    from movix.ui.qt import WorkspaceWindow

    original_delete_later = WorkspaceWindow.deleteLater

    def deleteLater(self: Any) -> None:
        close_workspace_preview_runtimes(self)
        original_delete_later(self)

    WorkspaceWindow.deleteLater = deleteLater
    _DELETE_LATER_PATCHED = True


def _dispose_top_level_widgets(application: Any) -> None:
    for widget in tuple(application.topLevelWidgets()):
        # A test-owned WorkspaceWindow is dropped with deleteLater rather than
        # the user-facing Exit transaction, so stop its Preview decode workers
        # before Qt destroys the widget tree.  Other tab runtimes are owned by
        # the widget tree and are destroyed with it.
        close_workspace_preview_runtimes(widget)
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
