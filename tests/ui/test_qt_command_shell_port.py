from __future__ import annotations

import importlib.util
import inspect
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import movix.app as app
from movix.app import (
    CommandId,
    CommandResult,
    CommandResultStatus,
    CommandRouter,
    CommandShellEffect,
    CommandShellEffectKind,
    CommandState,
    CommandStateSnapshot,
)


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


_PRODUCT_COMMAND_IDS = frozenset(
    {
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_OPEN,
        CommandId.DOCUMENT_CLOSE,
        CommandId.DOCUMENT_SAVE,
        CommandId.DOCUMENT_SAVE_AS,
        CommandId.APPLICATION_EXIT,
        CommandId.EDIT_UNDO,
        CommandId.EDIT_REDO,
        CommandId.EDIT_SPLIT,
        CommandId.EDIT_DELETE,
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.PLAYBACK_BEGIN,
        CommandId.PLAYBACK_RETRY,
        CommandId.EXPORT_OPEN_PANEL,
        CommandId.EXPORT_START,
        CommandId.EXPORT_CANCEL,
        CommandId.EXPORT_RETRY,
        CommandId.EXPORT_OPEN_OUTPUT,
        CommandId.HELP_ABOUT,
    }
)
_CHECKABLE_COMMAND_IDS = frozenset(
    {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.EXPORT_OPEN_PANEL,
    }
)


class _MediaOwner:
    def __init__(self, *, outcome: object = True, events: list[object] | None = None) -> None:
        self.outcome = outcome
        self.events = [] if events is None else events
        self.calls: list[bool] = []
        self.expanded = False

    def set_media_panel_expanded(self, expanded: bool) -> object:
        self.calls.append(expanded)
        self.events.append(("media-owner", expanded))
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        if self.outcome is True:
            self.expanded = expanded
        return self.outcome


class _ExportOwner:
    def __init__(self, *, outcome: object = True, events: list[object] | None = None) -> None:
        self.outcome = outcome
        self.events = [] if events is None else events
        self.calls: list[bool] = []
        self.visible = False

    def set_export_panel_visible(self, visible: bool) -> object:
        self.calls.append(visible)
        self.events.append(("export-owner", visible))
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        if self.outcome is True:
            self.visible = visible
        return self.outcome


class _ThemeOwner:
    def __init__(self, *, light_outcome: object = True, dark_outcome: object = True, events: list[object] | None = None) -> None:
        self.light_outcome = light_outcome
        self.dark_outcome = dark_outcome
        self.events = [] if events is None else events
        self.calls: list[str] = []
        self.light_active = False

    def activate_light(self) -> object:
        self.calls.append("light")
        self.events.append(("theme-owner", "light"))
        if isinstance(self.light_outcome, BaseException):
            raise self.light_outcome
        if self.light_outcome is True:
            self.light_active = True
        return self.light_outcome

    def activate_dark(self) -> object:
        self.calls.append("dark")
        self.events.append(("theme-owner", "dark"))
        if isinstance(self.dark_outcome, BaseException):
            raise self.dark_outcome
        if self.dark_outcome is True:
            self.light_active = False
        return self.dark_outcome


class _ExitRequestPort:
    def __init__(self) -> None:
        self.calls = 0

    def request_application_exit(self) -> None:
        self.calls += 1


class _PortWindowMixin:
    controller: Any
    close_events: list[bool]

    def closeEvent(self, event: Any) -> None:
        self.controller.handle_close_event(self, event)
        self.close_events.append(event.isAccepted())


@pytest.fixture(scope="module")
def qt_app() -> Any:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    application = QApplication.instance() or QApplication([])
    previous_quit_on_last_window_closed = application.quitOnLastWindowClosed()
    application.setQuitOnLastWindowClosed(False)
    try:
        yield application
    finally:
        application.setQuitOnLastWindowClosed(previous_quit_on_last_window_closed)


@pytest.fixture
def make_port(qt_app: Any) -> Any:
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QMainWindow
    from movix.ui.qt.command_result_driver import _QtCommandModalState
    from movix.ui.qt.command_shell_port import _QtNativeCommandShellEffectPort
    from movix.ui.qt.window_close import _QtWindowCloseController

    resources: list[tuple[Any, Any, Any]] = []

    class _PortWindow(_PortWindowMixin, QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.controller: Any | None = None
            self.close_events: list[bool] = []

    def create(
        *,
        media_owner: object | None = None,
        export_owner: object | None = None,
        theme_owner: object | None = None,
        window: Any | None = None,
        modal_state: Any | None = None,
        controller: Any | None = None,
    ) -> tuple[Any, Any, Any, Any, Any, Any, Any]:
        media = _MediaOwner() if media_owner is None else media_owner
        export = _ExportOwner() if export_owner is None else export_owner
        theme = _ThemeOwner() if theme_owner is None else theme_owner
        actual_window = _PortWindow() if window is None else window
        actual_modal_state = (
            _QtCommandModalState() if modal_state is None else modal_state
        )
        exit_port = _ExitRequestPort()
        actual_controller = (
            _QtWindowCloseController(
                window=actual_window,
                exit_request_port=exit_port,
            )
            if controller is None
            else controller
        )
        if getattr(actual_window, "controller", None) is None:
            actual_window.controller = actual_controller
        port = _QtNativeCommandShellEffectPort(
            window=actual_window,
            media_panel_owner=media,
            export_panel_owner=export,
            semantic_theme_owner=theme,
            modal_state=actual_modal_state,
            window_close_controller=actual_controller,
        )
        resources.append((port, actual_controller, actual_window))
        return (
            port,
            media,
            export,
            theme,
            actual_window,
            actual_modal_state,
            exit_port,
        )

    try:
        yield create
    finally:
        for port, controller, window in reversed(resources):
            port.close()
            controller.close()
            try:
                window.hide()
                window.deleteLater()
            except RuntimeError:
                pass
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qt_app.processEvents()


def _failure_code(value: object) -> str:
    from movix.ui.qt.command_shell_effects import _QtCommandShellEffectFailure

    assert isinstance(value, _QtCommandShellEffectFailure)
    return value.code


def test_owner_protocols_are_narrow_and_have_the_fixed_signatures() -> None:
    from movix.ui.qt.command_shell_port import (
        _QtExportPanelOwner,
        _QtMediaPanelOwner,
        _QtSemanticThemeOwner,
    )

    expectations = (
        (_QtMediaPanelOwner, ("set_media_panel_expanded",), ("self", "expanded")),
        (_QtExportPanelOwner, ("set_export_panel_visible",), ("self", "visible")),
        (_QtSemanticThemeOwner, ("activate_light", "activate_dark"), ("self",)),
    )
    for protocol, methods, parameters in expectations:
        protocol_methods = tuple(
            name
            for name, value in vars(protocol).items()
            if callable(value) and not name.startswith("_")
        )
        assert protocol_methods == methods
        for method in methods:
            assert tuple(inspect.signature(getattr(protocol, method)).parameters) == parameters


def test_constructor_validates_owners_window_modal_and_controller(
    make_port: Any,
    qt_app: Any,
) -> None:
    del qt_app

    from PySide6.QtWidgets import QMainWindow
    from movix.ui.qt.command_result_driver import _QtCommandModalState
    from movix.ui.qt.command_shell_port import _QtNativeCommandShellEffectPort
    from movix.ui.qt.window_close import _QtWindowCloseController

    _, media, export, theme, window, modal_state, exit_port = make_port()
    controller = _QtWindowCloseController(
        window=window,
        exit_request_port=exit_port,
    )
    with pytest.raises(TypeError, match="window must be a QMainWindow"):
        _QtNativeCommandShellEffectPort(
            window=object(),
            media_panel_owner=media,
            export_panel_owner=export,
            semantic_theme_owner=theme,
            modal_state=modal_state,
            window_close_controller=controller,
        )
    with pytest.raises(TypeError, match="media_panel_owner.set_media_panel_expanded"):
        _QtNativeCommandShellEffectPort(
            window=QMainWindow(),
            media_panel_owner=object(),
            export_panel_owner=export,
            semantic_theme_owner=theme,
            modal_state=modal_state,
            window_close_controller=controller,
        )
    with pytest.raises(TypeError, match="incompatible signature"):
        _QtNativeCommandShellEffectPort(
            window=QMainWindow(),
            media_panel_owner=type(
                "WrongMediaOwner",
                (),
                {"set_media_panel_expanded": lambda self: True},
            )(),
            export_panel_owner=export,
            semantic_theme_owner=theme,
            modal_state=modal_state,
            window_close_controller=controller,
        )
    with pytest.raises(TypeError, match="export_panel_owner.set_export_panel_visible"):
        _QtNativeCommandShellEffectPort(
            window=QMainWindow(),
            media_panel_owner=media,
            export_panel_owner=object(),
            semantic_theme_owner=theme,
            modal_state=modal_state,
            window_close_controller=controller,
        )
    with pytest.raises(TypeError, match="semantic_theme_owner.activate_dark"):
        _QtNativeCommandShellEffectPort(
            window=QMainWindow(),
            media_panel_owner=media,
            export_panel_owner=export,
            semantic_theme_owner=type(
                "IncompleteThemeOwner",
                (),
                {"activate_light": lambda self: True},
            )(),
            modal_state=modal_state,
            window_close_controller=controller,
        )
    with pytest.raises(TypeError, match="modal_state must be"):
        _QtNativeCommandShellEffectPort(
            window=QMainWindow(),
            media_panel_owner=media,
            export_panel_owner=export,
            semantic_theme_owner=theme,
            modal_state=object(),
            window_close_controller=controller,
        )
    with pytest.raises(TypeError, match="window_close_controller must be"):
        _QtNativeCommandShellEffectPort(
            window=QMainWindow(),
            media_panel_owner=media,
            export_panel_owner=export,
            semantic_theme_owner=theme,
            modal_state=_QtCommandModalState(),
            window_close_controller=object(),
        )


def test_constructor_requires_controller_bound_to_the_exact_same_window(
    make_port: Any,
) -> None:
    from movix.ui.qt.command_shell_port import _QtNativeCommandShellEffectPort

    (
        first_port,
        first_media,
        first_export,
        first_theme,
        first_window,
        first_modal_state,
        first_exit_port,
    ) = make_port()
    matching_port = _QtNativeCommandShellEffectPort(
        window=first_window,
        media_panel_owner=first_media,
        export_panel_owner=first_export,
        semantic_theme_owner=first_theme,
        modal_state=first_modal_state,
        window_close_controller=first_port._window_close_controller,
    )
    (
        _second_port,
        second_media,
        second_export,
        second_theme,
        second_window,
        second_modal_state,
        second_exit_port,
    ) = make_port()

    try:
        with pytest.raises(
            ValueError,
            match="window_close_controller must be bound to window",
        ):
            _QtNativeCommandShellEffectPort(
                window=second_window,
                media_panel_owner=second_media,
                export_panel_owner=second_export,
                semantic_theme_owner=second_theme,
                modal_state=second_modal_state,
                window_close_controller=first_port._window_close_controller,
            )
    finally:
        matching_port.close()

    assert first_window.close_events == []
    assert second_window.close_events == []
    assert first_exit_port.calls == 0
    assert second_exit_port.calls == 0
    assert first_media.calls == []
    assert first_export.calls == []
    assert first_theme.calls == []
    assert second_media.calls == []
    assert second_export.calls == []
    assert second_theme.calls == []


@pytest.mark.parametrize(
    ("method_name", "arguments", "owner_name", "expected_calls"),
    (
        ("set_media_panel_visible", (True,), "media", [True]),
        ("set_export_panel_visible", (True,), "export", [True]),
        ("activate_light_theme", (), "theme", ["light"]),
        ("activate_dark_theme", (), "theme", ["dark"]),
    ),
)
def test_owner_effects_delegate_once_and_accept_only_strict_true(
    make_port: Any,
    method_name: str,
    arguments: tuple[object, ...],
    owner_name: str,
    expected_calls: list[object],
) -> None:
    port, media, export, theme, _window, _modal_state, _exit_port = make_port()

    assert getattr(port, method_name)(*arguments) is None

    owner = {"media": media, "export": export, "theme": theme}[owner_name]
    assert owner.calls == expected_calls


@pytest.mark.parametrize(
    ("method_name", "arguments", "owner_factory", "failure_code"),
    (
        (
            "set_media_panel_visible",
            (False,),
            lambda: (_MediaOwner(outcome=False), _ExportOwner(), _ThemeOwner()),
            "media_panel_unavailable",
        ),
        (
            "set_export_panel_visible",
            (False,),
            lambda: (_MediaOwner(), _ExportOwner(outcome=False), _ThemeOwner()),
            "export_panel_unavailable",
        ),
        (
            "activate_light_theme",
            (),
            lambda: (_MediaOwner(), _ExportOwner(), _ThemeOwner(light_outcome=False)),
            "theme_activation_failed",
        ),
        (
            "activate_dark_theme",
            (),
            lambda: (_MediaOwner(), _ExportOwner(), _ThemeOwner(dark_outcome=False)),
            "theme_activation_failed",
        ),
    ),
)
def test_owner_false_maps_to_the_one_expected_failure(
    make_port: Any,
    method_name: str,
    arguments: tuple[object, ...],
    owner_factory: Callable[[], tuple[object, object, object]],
    failure_code: str,
) -> None:
    media, export, theme = owner_factory()
    port, *_rest = make_port(
        media_owner=media,
        export_owner=export,
        theme_owner=theme,
    )

    assert _failure_code(getattr(port, method_name)(*arguments)) == failure_code


@pytest.mark.parametrize(
    ("method_name", "arguments", "owner_factory"),
    (
        (
            "set_media_panel_visible",
            (True,),
            lambda: (_MediaOwner(outcome=None), _ExportOwner(), _ThemeOwner()),
        ),
        (
            "set_export_panel_visible",
            (True,),
            lambda: (_MediaOwner(), _ExportOwner(outcome=1), _ThemeOwner()),
        ),
        (
            "activate_light_theme",
            (),
            lambda: (_MediaOwner(), _ExportOwner(), _ThemeOwner(light_outcome="yes")),
        ),
        (
            "activate_dark_theme",
            (),
            lambda: (_MediaOwner(), _ExportOwner(), _ThemeOwner(dark_outcome=object())),
        ),
    ),
)
def test_owner_non_bool_is_a_protocol_violation(
    make_port: Any,
    method_name: str,
    arguments: tuple[object, ...],
    owner_factory: Callable[[], tuple[object, object, object]],
) -> None:
    media, export, theme = owner_factory()
    port, *_rest = make_port(
        media_owner=media,
        export_owner=export,
        theme_owner=theme,
    )

    with pytest.raises(TypeError, match="must return a bool"):
        getattr(port, method_name)(*arguments)


@pytest.mark.parametrize(
    ("method_name", "arguments", "owner_factory", "error"),
    (
        (
            "set_media_panel_visible",
            (False,),
            lambda error: (_MediaOwner(outcome=error), _ExportOwner(), _ThemeOwner()),
            RuntimeError("media failed"),
        ),
        (
            "set_export_panel_visible",
            (False,),
            lambda error: (_MediaOwner(), _ExportOwner(outcome=error), _ThemeOwner()),
            RuntimeError("export failed"),
        ),
        (
            "activate_light_theme",
            (),
            lambda error: (_MediaOwner(), _ExportOwner(), _ThemeOwner(light_outcome=error)),
            RuntimeError("light failed"),
        ),
        (
            "activate_dark_theme",
            (),
            lambda error: (_MediaOwner(), _ExportOwner(), _ThemeOwner(dark_outcome=error)),
            RuntimeError("dark failed"),
        ),
    ),
)
def test_owner_unknown_exception_propagates_unchanged(
    make_port: Any,
    method_name: str,
    arguments: tuple[object, ...],
    owner_factory: Callable[[BaseException], tuple[object, object, object]],
    error: RuntimeError,
) -> None:
    media, export, theme = owner_factory(error)
    port, *_rest = make_port(
        media_owner=media,
        export_owner=export,
        theme_owner=theme,
    )

    with pytest.raises(RuntimeError) as raised:
        getattr(port, method_name)(*arguments)
    assert raised.value is error


def test_panel_arguments_must_be_strict_bools_without_owner_calls(make_port: Any) -> None:
    port, media, export, _theme, _window, _modal_state, _exit_port = make_port()

    for method, value in (
        (port.set_media_panel_visible, 1),
        (port.set_export_panel_visible, "true"),
    ):
        with pytest.raises(TypeError, match="target_visible must be a bool"):
            method(value)  # type: ignore[arg-type]
    assert media.calls == []
    assert export.calls == []


def test_show_about_uses_current_window_modal_state_and_existing_focus_restoration(
    make_port: Any,
    monkeypatch: pytest.MonkeyPatch,
    qt_app: Any,
) -> None:
    import movix.ui.qt.command_shell_port as shell_port
    from PySide6.QtWidgets import QPushButton

    events: list[object] = []
    port, _media, _export, _theme, window, modal_state, _exit_port = make_port()
    button = QPushButton("focus", window)
    window.setCentralWidget(button)
    window.show()
    button.setFocus()
    qt_app.processEvents()
    modal_state.changed.connect(lambda active: events.append(("modal", active)))

    class _FocusRestoration:
        def __enter__(self) -> _FocusRestoration:
            events.append("focus-enter")
            return self

        def __exit__(self, *_arguments: object) -> bool:
            events.append("focus-exit")
            return False

    class _MessageBox:
        @staticmethod
        def about(parent: object, title: str, text: str) -> None:
            events.append(("about", parent, title, text))

    monkeypatch.setattr(shell_port, "_QtFocusRestoration", _FocusRestoration)
    monkeypatch.setattr(shell_port, "QMessageBox", _MessageBox)

    assert port.show_about() is None

    assert events == [
        "focus-enter",
        ("modal", True),
        ("about", window, "Movix", "桌面优先的视频编辑器"),
        ("modal", False),
        "focus-exit",
    ]
    assert modal_state.active is False


def test_show_about_restores_actual_focus_after_native_return(
    make_port: Any,
    monkeypatch: pytest.MonkeyPatch,
    qt_app: Any,
) -> None:
    import movix.ui.qt.command_shell_port as shell_port
    from PySide6.QtWidgets import QPushButton

    port, _media, _export, _theme, window, _modal_state, _exit_port = make_port()
    button = QPushButton("focus", window)
    window.setCentralWidget(button)
    window.show()
    button.setFocus()
    qt_app.processEvents()
    monkeypatch.setattr(
        shell_port.QMessageBox,
        "about",
        lambda parent, title, text: (parent.clearFocus(), title, text),
    )

    assert port.show_about() is None
    assert qt_app.focusWidget() is button


def test_show_about_exception_restores_modal_state_and_propagates(
    make_port: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.ui.qt.command_shell_port as shell_port

    error = RuntimeError("about failed")
    port, _media, _export, _theme, _window, modal_state, _exit_port = make_port()
    modal_events: list[bool] = []
    modal_state.changed.connect(modal_events.append)

    class _MessageBox:
        @staticmethod
        def about(_parent: object, _title: str, _text: str) -> None:
            raise error

    monkeypatch.setattr(shell_port, "QMessageBox", _MessageBox)

    with pytest.raises(RuntimeError) as raised:
        port.show_about()
    assert raised.value is error
    assert modal_events == [True, False]
    assert modal_state.active is False


def test_closed_or_destroyed_window_makes_about_and_terminal_unavailable(
    make_port: Any,
    monkeypatch: pytest.MonkeyPatch,
    qt_app: Any,
) -> None:
    import movix.ui.qt.command_shell_port as shell_port
    from PySide6.QtCore import QCoreApplication, QEvent

    native_calls: list[object] = []
    port, _media, _export, _theme, window, _modal_state, exit_port = make_port()
    monkeypatch.setattr(
        shell_port.QMessageBox,
        "about",
        lambda *arguments: native_calls.append(arguments),
    )
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_app.processEvents()

    assert _failure_code(port.show_about()) == "about_unavailable"
    assert _failure_code(port.close_application()) == "terminal_close_unavailable"
    assert native_calls == []
    assert exit_port.calls == 0


def test_open_output_uses_exact_local_url_without_reading_or_writing_the_path(
    make_port: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.ui.qt.command_shell_port as shell_port

    calls: list[object] = []
    output_path = (Path.cwd() / "does-not-exist" / "output.mp4").resolve()
    assert output_path.exists() is False
    port, _media, _export, _theme, _window, _modal_state, _exit_port = make_port()

    class _DesktopServices:
        @staticmethod
        def openUrl(url: object) -> bool:
            calls.append(url)
            return True

    monkeypatch.setattr(shell_port, "QDesktopServices", _DesktopServices)

    assert port.open_output(output_path) is None
    assert len(calls) == 1
    assert calls[0] == shell_port.QUrl.fromLocalFile(str(output_path))


@pytest.mark.parametrize(
    ("returned", "expected_exception", "expected_code"),
    (
        (False, None, "output_open_failed"),
        (None, TypeError, None),
        (RuntimeError("open failed"), RuntimeError, None),
    ),
)
def test_open_output_maps_false_and_propagates_protocol_or_unknown_failures(
    make_port: Any,
    monkeypatch: pytest.MonkeyPatch,
    returned: object,
    expected_exception: type[BaseException] | None,
    expected_code: str | None,
) -> None:
    import movix.ui.qt.command_shell_port as shell_port

    output_path = (Path.cwd() / "output.mp4").resolve()
    port, _media, _export, _theme, _window, _modal_state, _exit_port = make_port()

    class _DesktopServices:
        @staticmethod
        def openUrl(_url: object) -> object:
            if isinstance(returned, BaseException):
                raise returned
            return returned

    monkeypatch.setattr(shell_port, "QDesktopServices", _DesktopServices)

    if expected_exception is None:
        assert _failure_code(port.open_output(output_path)) == expected_code
    else:
        with pytest.raises(expected_exception) as raised:
            port.open_output(output_path)
        if isinstance(returned, BaseException):
            assert raised.value is returned


def test_open_output_rejects_non_absolute_or_non_path_before_platform_call(
    make_port: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.ui.qt.command_shell_port as shell_port

    calls: list[object] = []
    port, _media, _export, _theme, _window, _modal_state, _exit_port = make_port()
    monkeypatch.setattr(
        shell_port.QDesktopServices,
        "openUrl",
        lambda url: calls.append(url) or True,
    )

    with pytest.raises(TypeError, match="output_path must be a Path"):
        port.open_output("output.mp4")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="output_path must be absolute"):
        port.open_output(Path("output.mp4"))
    assert calls == []


def test_terminal_close_delegates_to_the_existing_controller_and_keeps_window_alive(
    make_port: Any,
) -> None:
    from PySide6.QtCore import Qt

    port, _media, _export, _theme, window, _modal_state, exit_port = make_port()

    assert not window.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    assert port.close_application() is None
    assert window.close_events == [True]
    assert exit_port.calls == 0
    assert window.isVisible() is False


@pytest.mark.parametrize(
    ("returned", "expected_exception", "expected_code"),
    (
        (False, None, "terminal_close_unavailable"),
        (None, TypeError, None),
        (RuntimeError("terminal failed"), RuntimeError, None),
    ),
)
def test_terminal_close_maps_only_expected_controller_false(
    make_port: Any,
    monkeypatch: pytest.MonkeyPatch,
    returned: object,
    expected_exception: type[BaseException] | None,
    expected_code: str | None,
) -> None:
    port, _media, _export, _theme, _window, _modal_state, _exit_port = make_port()

    def request_terminal_close() -> object:
        if isinstance(returned, BaseException):
            raise returned
        return returned

    monkeypatch.setattr(port._window_close_controller, "request_terminal_close", request_terminal_close)

    if expected_exception is None:
        assert _failure_code(port.close_application()) == expected_code
    else:
        with pytest.raises(expected_exception) as raised:
            port.close_application()
        if isinstance(returned, BaseException):
            assert raised.value is returned


def test_close_is_idempotent_and_stops_all_seven_effect_side_effects(
    make_port: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.ui.qt.command_shell_port as shell_port

    native_calls: list[object] = []
    port, media, export, theme, _window, modal_state, _exit_port = make_port()
    monkeypatch.setattr(
        shell_port.QMessageBox,
        "about",
        lambda *arguments: native_calls.append(("about", arguments)),
    )
    monkeypatch.setattr(
        shell_port.QDesktopServices,
        "openUrl",
        lambda url: native_calls.append(("open", url)) or True,
    )
    monkeypatch.setattr(
        port._window_close_controller,
        "request_terminal_close",
        lambda: native_calls.append(("close",)) or True,
    )
    port.close()
    port.close()

    assert _failure_code(port.set_media_panel_visible(True)) == "media_panel_unavailable"
    assert _failure_code(port.set_export_panel_visible(True)) == "export_panel_unavailable"
    assert _failure_code(port.activate_light_theme()) == "theme_activation_failed"
    assert _failure_code(port.activate_dark_theme()) == "theme_activation_failed"
    assert _failure_code(port.show_about()) == "about_unavailable"
    assert _failure_code(port.open_output((Path.cwd() / "output.mp4").resolve())) == "output_open_failed"
    assert _failure_code(port.close_application()) == "terminal_close_unavailable"
    assert media.calls == []
    assert export.calls == []
    assert theme.calls == []
    assert native_calls == []
    assert modal_state.active is False


class _InteractionRouter(CommandRouter):
    def __init__(
        self,
        *,
        media: _MediaOwner,
        export: _ExportOwner,
        theme: _ThemeOwner,
        events: list[object],
        closed: bool = False,
    ) -> None:
        self._media = media
        self._export = export
        self._theme = theme
        self._events = events
        self._closed = closed
        self.snapshot_calls = 0
        self.dispatch_calls = 0
        self.continue_pending_calls = 0

    def snapshot(self) -> CommandStateSnapshot:
        self.snapshot_calls += 1
        self._events.append(
            (
                "snapshot",
                self._media.expanded,
                self._export.visible,
                self._theme.light_active,
            )
        )
        return _snapshot(
            self.snapshot_calls,
            media_visible=self._media.expanded,
            export_visible=self._export.visible,
            theme_light_active=self._theme.light_active,
            session_id=None if self._closed else "session-1",
        )

    def dispatch(self, _invocation: object) -> object:
        self.dispatch_calls += 1
        raise AssertionError("shell effect integration must not dispatch")

    def continue_pending(self, _invocation: object) -> object:
        self.continue_pending_calls += 1
        raise AssertionError("shell effect integration must not continue pending")


class _UnusedDialogPort:
    def _unexpected(self) -> None:
        raise AssertionError("shell effect integration must not open dialogs")

    def choose_new_project_target(self, _suggested_path: Path | None) -> Path | None:
        self._unexpected()

    def choose_open_project_path(self, _suggested_path: Path | None) -> Path | None:
        self._unexpected()

    def choose_save_as_target(self, _suggested_path: Path | None) -> Path | None:
        self._unexpected()

    def choose_export_target(self, _suggested_path: Path | None) -> Path | None:
        self._unexpected()

    def confirm_project_replace(self, _path: Path) -> bool:
        self._unexpected()

    def confirm_export_replace(self, _path: Path) -> bool:
        self._unexpected()

    def choose_dirty_action(
        self,
        _command_id: CommandId,
        _project_revision: int,
    ) -> app.DocumentDirtyAction | None:
        self._unexpected()

    def choose_exit_export_action(self, _export_job_id: str) -> app.ExitExportAction | None:
        self._unexpected()


def _snapshot(
    command_revision: int,
    *,
    media_visible: bool = False,
    export_visible: bool = False,
    theme_light_active: bool = False,
    session_id: str | None = "session-1",
) -> CommandStateSnapshot:
    checked = {
        CommandId.VIEW_MEDIA_PANEL: media_visible,
        CommandId.EXPORT_OPEN_PANEL: export_visible,
        CommandId.VIEW_THEME_LIGHT: theme_light_active,
        CommandId.VIEW_THEME_DARK: not theme_light_active,
    }
    return CommandStateSnapshot(
        session_id=session_id,
        document_revision=0,
        command_revision=command_revision,
        states=tuple(
            CommandState(
                command_id=command_id,
                enabled=command_id in _PRODUCT_COMMAND_IDS,
                reason_code=(
                    None
                    if command_id in _PRODUCT_COMMAND_IDS
                    else app.CommandReasonCode.FEATURE_UNAVAILABLE
                ),
                user_text=None,
                visible=command_id in _PRODUCT_COMMAND_IDS,
                checked=(
                    checked.get(command_id, False)
                    if command_id in _CHECKABLE_COMMAND_IDS
                    else None
                ),
            )
            for command_id in CommandId
        ),
    )


@pytest.fixture
def make_driver_integration(qt_app: Any) -> Any:
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QMainWindow
    from movix.ui.qt.command_actions import _QtCommandActionRegistry
    from movix.ui.qt.command_continuation import _QtCommandContinuationDriver
    from movix.ui.qt.command_dispatch import _QtCommandDispatchBridge
    from movix.ui.qt.command_result_driver import (
        _QtCommandModalState,
        _QtCommandResultDriver,
    )
    from movix.ui.qt.command_shell_effects import _QtCommandShellEffectDriver
    from movix.ui.qt.command_shell_port import _QtNativeCommandShellEffectPort
    from movix.ui.qt.window_close import _QtWindowCloseController

    resources: list[tuple[Any, ...]] = []

    class _DriverWindow(_PortWindowMixin, QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.controller: Any | None = None
            self.close_events: list[bool] = []

    def create(*, owner_outcome: object = True, closed: bool = False) -> tuple[Any, ...]:
        events: list[object] = []
        media = _MediaOwner(outcome=owner_outcome, events=events)
        export = _ExportOwner(events=events)
        theme = _ThemeOwner(events=events)
        router = _InteractionRouter(
            media=media,
            export=export,
            theme=theme,
            events=events,
            closed=closed,
        )
        window = _DriverWindow()
        exit_port = _ExitRequestPort()
        controller = _QtWindowCloseController(
            window=window,
            exit_request_port=exit_port,
        )
        window.controller = controller
        modal_state = _QtCommandModalState()
        port = _QtNativeCommandShellEffectPort(
            window=window,
            media_panel_owner=media,
            export_panel_owner=export,
            semantic_theme_owner=theme,
            modal_state=modal_state,
            window_close_controller=controller,
        )
        registry = _QtCommandActionRegistry()
        bridge = _QtCommandDispatchBridge(router=router, registry=registry)
        result_driver = _QtCommandResultDriver(
            bridge=bridge,
            dialog_port=_UnusedDialogPort(),
            modal_state=modal_state,
            target_exists=lambda _path: False,
        )
        continuation_driver = _QtCommandContinuationDriver(
            result_driver=result_driver,
            router=router,
            registry=registry,
        )
        shell_driver = _QtCommandShellEffectDriver(
            continuation_driver=continuation_driver,
            bridge=bridge,
            effect_port=port,
        )
        resources.append(
            (
                shell_driver,
                continuation_driver,
                result_driver,
                bridge,
                registry,
                port,
                controller,
                window,
            )
        )
        return (
            events,
            media,
            export,
            theme,
            router,
            window,
            exit_port,
            registry,
            bridge,
            continuation_driver,
            shell_driver,
        )

    try:
        yield create
    finally:
        for resource in reversed(resources):
            (
                shell_driver,
                continuation_driver,
                result_driver,
                bridge,
                registry,
                port,
                controller,
                window,
            ) = resource
            shell_driver.close()
            continuation_driver.close()
            result_driver.close()
            bridge.close()
            registry.close()
            port.close()
            controller.close()
            for item in (
                shell_driver,
                continuation_driver,
                result_driver,
                bridge,
                registry,
            ):
                item.deleteLater()
            try:
                window.hide()
                window.deleteLater()
            except RuntimeError:
                pass
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qt_app.processEvents()


def _effect_result(
    kind: CommandShellEffectKind,
    command_id: CommandId,
    **effect_fields: object,
) -> CommandResult:
    return CommandResult(
        CommandResultStatus.EFFECT_REQUIRED,
        command_id,
        _snapshot(0),
        effect=CommandShellEffect(kind, **effect_fields),
    )


def test_driver_integration_commits_owner_before_fresh_snapshot_registry_and_completion(
    make_driver_integration: Any,
) -> None:
    (
        events,
        media,
        _export,
        _theme,
        router,
        _window,
        _exit_port,
        registry,
        bridge,
        continuation_driver,
        shell_driver,
    ) = make_driver_integration()
    original_apply_snapshot = registry.apply_snapshot

    def apply_snapshot(snapshot: CommandStateSnapshot) -> bool:
        events.append(("registry", snapshot.command_revision))
        return original_apply_snapshot(snapshot)

    registry.apply_snapshot = apply_snapshot
    forwarded: list[object] = []
    completions: list[object] = []
    shell_driver.result_ready.connect(forwarded.append)
    shell_driver.effect_finished.connect(
        lambda completion: (
            events.append(("completion", completion.snapshot.command_revision)),
            completions.append(completion),
        )
    )

    continuation_driver.result_ready.emit(
        _effect_result(
            CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
            CommandId.VIEW_MEDIA_PANEL,
            target_visible=True,
        )
    )

    assert media.expanded is True
    assert events == [
        ("media-owner", True),
        ("snapshot", True, False, False),
        ("registry", 1),
        ("completion", 1),
    ]
    assert router.snapshot_calls == 1
    assert registry.action_for(CommandId.VIEW_MEDIA_PANEL).isChecked() is True
    assert forwarded == []
    assert len(completions) == 1
    assert completions[0].failure is None
    assert bridge._closed is False


@pytest.mark.parametrize(
    ("kind", "command_id", "expected_owner_event", "expected_checked"),
    (
        (
            CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE,
            CommandId.EXPORT_OPEN_PANEL,
            ("export-owner", True),
            True,
        ),
        (
            CommandShellEffectKind.ACTIVATE_LIGHT_THEME,
            CommandId.VIEW_THEME_LIGHT,
            ("theme-owner", "light"),
            True,
        ),
    ),
)
def test_driver_integration_reads_panel_or_theme_owner_commit_before_completion(
    make_driver_integration: Any,
    kind: CommandShellEffectKind,
    command_id: CommandId,
    expected_owner_event: tuple[object, ...],
    expected_checked: bool,
) -> None:
    (
        events,
        _media,
        _export,
        _theme,
        router,
        _window,
        _exit_port,
        registry,
        _bridge,
        continuation_driver,
        shell_driver,
    ) = make_driver_integration()
    original_apply_snapshot = registry.apply_snapshot

    def apply_snapshot(snapshot: CommandStateSnapshot) -> bool:
        events.append(("registry", snapshot.command_revision))
        return original_apply_snapshot(snapshot)

    registry.apply_snapshot = apply_snapshot
    completions: list[object] = []
    shell_driver.effect_finished.connect(
        lambda completion: (
            events.append(("completion", completion.snapshot.command_revision)),
            completions.append(completion),
        )
    )
    effect_fields = (
        {"target_visible": True}
        if kind is CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE
        else {}
    )

    continuation_driver.result_ready.emit(
        _effect_result(kind, command_id, **effect_fields)
    )

    assert events[0] == expected_owner_event
    assert events[1][0] == "snapshot"
    assert events[2] == ("registry", 1)
    assert events[3] == ("completion", 1)
    assert router.snapshot_calls == 1
    assert registry.action_for(command_id).isChecked() is expected_checked
    assert len(completions) == 1
    assert completions[0].failure is None


def test_driver_integration_expected_failure_refreshes_once_without_effect_replay(
    make_driver_integration: Any,
) -> None:
    (
        events,
        media,
        _export,
        _theme,
        router,
        _window,
        _exit_port,
        registry,
        _bridge,
        continuation_driver,
        shell_driver,
    ) = make_driver_integration(owner_outcome=False)
    completions: list[object] = []
    shell_driver.effect_finished.connect(completions.append)

    continuation_driver.result_ready.emit(
        _effect_result(
            CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
            CommandId.VIEW_MEDIA_PANEL,
            target_visible=True,
        )
    )

    assert media.calls == [True]
    assert media.expanded is False
    assert router.snapshot_calls == 1
    assert registry.action_for(CommandId.VIEW_MEDIA_PANEL).isChecked() is False
    assert len(completions) == 1
    assert _failure_code(completions[0].failure) == "media_panel_unavailable"
    assert events == [
        ("media-owner", True),
        ("snapshot", False, False, False),
    ]
    assert router.dispatch_calls == 0
    assert router.continue_pending_calls == 0


def test_terminal_effect_closes_window_then_completes_refresh_without_teardown(
    make_driver_integration: Any,
) -> None:
    from PySide6.QtCore import Qt

    (
        events,
        _media,
        _export,
        _theme,
        router,
        window,
        exit_port,
        registry,
        bridge,
        continuation_driver,
        shell_driver,
    ) = make_driver_integration(closed=True)
    completion_checks: list[object] = []

    def on_completion(completion: object) -> None:
        completion_checks.append(
            (
                completion,
                shell_driver._closed,
                bridge._closed,
                registry._closed,
                window.isVisible(),
            )
        )

    shell_driver.effect_finished.connect(on_completion)
    assert not window.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

    continuation_driver.result_ready.emit(
        _effect_result(
            CommandShellEffectKind.CLOSE_APPLICATION,
            CommandId.APPLICATION_EXIT,
        )
    )

    assert window.close_events == [True]
    assert exit_port.calls == 0
    assert router.snapshot_calls == 1
    assert events == [("snapshot", False, False, False)]
    assert len(completion_checks) == 1
    completion, shell_closed, bridge_closed, registry_closed, window_visible = completion_checks[0]
    assert completion.failure is None
    assert shell_closed is False
    assert bridge_closed is False
    assert registry_closed is False
    assert window_visible is False


def test_port_stays_private_and_has_no_second_executor_or_forbidden_dependencies() -> None:
    import movix.ui.qt as qt
    from movix.ui.qt import command_shell_port

    source = Path(command_shell_port.__file__).read_text(encoding="utf-8")

    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert len(qt.__all__) == len(set(qt.__all__)) == 20
    for private_name in (
        "_QtMediaPanelOwner",
        "_QtExportPanelOwner",
        "_QtSemanticThemeOwner",
        "_QtNativeCommandShellEffectPort",
    ):
        assert private_name not in app.__all__
        assert private_name not in qt.__all__
        assert not hasattr(qt, private_name)
        assert hasattr(command_shell_port, private_name)
    for forbidden in (
        "QApplication.quit",
        "wait_for_terminal",
        "QTimer",
        "QThread",
        "QComboBox",
        "CommandResult",
        "DocumentSession",
        "ExportCoordinator",
        "QAction",
        ".dispatch(",
        "continue_pending",
        "execute(",
        "service locator",
        "class _QtCommandShellEffectDriver",
    ):
        assert forbidden not in source
