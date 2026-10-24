from __future__ import annotations

import faulthandler
import importlib.util
import math
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.ui.support import close_workspace_preview_runtimes


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
_DELETE_LATER_PATCHED = False
_HANG_WATCHDOG_TIMEOUT_ENV = "MOVIX_UI_TEST_TIMEOUT_SECONDS"
_HANG_WATCHDOG_DUMP_ENV = "MOVIX_UI_HANG_DUMP"
_HANG_WATCHDOG_DEFAULT_TIMEOUT_SECONDS = 300.0
_HANG_WATCHDOG_DUMP_DIR = (
    Path(__file__).parents[1] / ".tmp" / "ui-hang-watchdog"
)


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


@pytest.fixture(autouse=True)
def _bounded_test_that_cannot_return(request: Any) -> Iterator[None]:
    """Turn a UI test that never returns into a bounded, diagnosable failure.

    A test blocked inside a nested Qt event loop - an unanswered modal
    ``QDialog.exec()`` or a worker that never settles - never returns to
    pytest, so no ``wait_for`` bound can fire and the whole run stalls with no
    result. The watchdog only reports: it writes every Python thread stack and
    aborts the run. It can never turn a timeout into a pass, and it never
    replaces the ordinary semantic-driver bounds.

    The bound covers a test blocked in C or holding a nested event loop. It
    cannot interrupt pure Python that never releases the GIL - CPython 3.12+
    compiles ``while True: pass`` into a loop that never checks for thread
    switches - which is why the hanging scenario in
    ``tests/ui/support/hang_watchdog_scenarios.py`` blocks the way a real
    nested loop does.

    ``MOVIX_UI_TEST_TIMEOUT_SECONDS`` changes the per-test bound (default 300 s)
    and ``MOVIX_UI_HANG_DUMP`` the dump file (default
    ``tests/.tmp/ui-hang-watchdog/stacks.log``, the discardable in-repository
    sink that survives the abort).
    """

    _HANG_WATCHDOG.arm(request.node.nodeid)
    try:
        yield
    finally:
        _HANG_WATCHDOG.disarm()


@pytest.fixture(scope="session", autouse=True)
def _close_hang_watchdog_sink() -> Iterator[None]:
    """Release the watchdog's stack-file handle with the session."""

    yield
    _HANG_WATCHDOG.close()


class _HangWatchdog:
    """Bound one test with a stack-dumping process abort.

    The bound is armed when a test starts and cancelled when it ends, so a
    completed test can never abort a later one, and the abort itself can only
    ever produce a bounded failure. Both the bound and the sink are read from
    the environment once, with an explicit error for an unusable value.
    """

    def __init__(self) -> None:
        self._stream: Any | None = None
        self._armed_node_id: str | None = None

    @property
    def armed_node_id(self) -> str | None:
        """The test currently bounded, or ``None`` when disarmed."""

        return self._armed_node_id

    @property
    def sink_closed(self) -> bool:
        """Whether the stack-dump file handle is released."""

        return self._stream is None or self._stream.closed

    def arm(self, node_id: str) -> None:
        timeout_seconds = _hang_watchdog_timeout_seconds()
        stream = self._dump_stream()
        # The test identity belongs in the dump: after the abort the file is
        # the only place that says which test never returned.
        stream.write(
            f"\n----- {time.strftime('%Y-%m-%d %H:%M:%S')} watchdog armed: "
            f"{node_id} (bound {timeout_seconds:g} s) -----\n"
        )
        stream.flush()
        faulthandler.dump_traceback_later(
            timeout_seconds,
            exit=True,
            file=stream,
        )
        self._armed_node_id = node_id

    def disarm(self) -> None:
        faulthandler.cancel_dump_traceback_later()
        self._armed_node_id = None

    def close(self) -> None:
        self.disarm()
        stream, self._stream = self._stream, None
        if stream is not None and not stream.closed:
            stream.close()

    def _dump_stream(self) -> Any:
        if self._stream is not None:
            return self._stream
        override = os.environ.get(_HANG_WATCHDOG_DUMP_ENV)
        path = (
            Path(override)
            if override
            else _HANG_WATCHDOG_DUMP_DIR / "stacks.log"
        )
        if path.is_dir():
            raise RuntimeError(
                f"{_HANG_WATCHDOG_DUMP_ENV} must name a stack-dump file, "
                f"not a directory: {path}"
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._stream = path.open("a", encoding="utf-8", buffering=1)
        except OSError as error:
            raise RuntimeError(
                f"{_HANG_WATCHDOG_DUMP_ENV} stack-dump file {path} cannot be "
                f"opened: {error}"
            ) from error
        return self._stream


def _hang_watchdog_timeout_seconds() -> float:
    """The per-test bound, or an explicit error for an unusable value."""

    raw = os.environ.get(_HANG_WATCHDOG_TIMEOUT_ENV)
    if raw is None or not raw.strip():
        return _HANG_WATCHDOG_DEFAULT_TIMEOUT_SECONDS
    try:
        seconds = float(raw)
    except ValueError:
        seconds = math.nan
    if not math.isfinite(seconds) or seconds <= 0.0:
        raise RuntimeError(
            f"{_HANG_WATCHDOG_TIMEOUT_ENV} must be a positive number of "
            f"seconds, got {raw!r}"
        )
    return seconds


_HANG_WATCHDOG = _HangWatchdog()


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


@pytest.fixture(autouse=True)
def _isolated_project_recovery_root(
    qt_application: Any | None,
    tmp_path: Any,
) -> Iterator[None]:
    """Bind the Project recovery directory to a per-test temporary scope.

    Recovery protection copies complete Project versions to disk. A test must
    never reach the developer's real recovery directory, so every UI test binds
    an explicit root through the same application-level binding the production
    composition uses. This is storage configuration, not a product test path.
    """

    if qt_application is None:
        yield
        return

    from movix.ui.qt._project_recovery_binding import (
        _bind_project_recovery_root,
        _project_recovery_root,
        _unbind_project_recovery_root,
    )

    application = qt_application
    root = tmp_path / "project-recovery"
    previous = _project_recovery_root(application)
    _bind_project_recovery_root(application, root)
    try:
        yield
    finally:
        _unbind_project_recovery_root(application)
        if previous != root:
            _bind_project_recovery_root(application, previous)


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
        _close_workspace_recovery(self)
        original_delete_later(self)

    WorkspaceWindow.deleteLater = deleteLater
    _DELETE_LATER_PATCHED = True


def _close_workspace_recovery(window: Any) -> None:
    """Release a test-dropped window's recovery writer before Qt teardown."""
    close = getattr(window, "_close_project_recovery", None)
    if callable(close):
        close(timeout=2.0)


def _dispose_top_level_widgets(application: Any) -> None:
    for widget in tuple(application.topLevelWidgets()):
        # A test-owned WorkspaceWindow is dropped with deleteLater rather than
        # the user-facing Exit transaction, so stop its Preview decode workers
        # and recovery writer before Qt destroys the widget tree.  Other tab
        # runtimes are owned by the widget tree and are destroyed with it.
        close_workspace_preview_runtimes(widget)
        _close_workspace_recovery(widget)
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
