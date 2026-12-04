"""Small semantic drivers for product-level Qt intent tests."""

from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any


class SemanticUiTimeout(AssertionError):
    """Raised when a semantic UI condition does not settle in time."""


def _application(application: Any | None) -> Any:
    if application is not None:
        return application
    from PySide6.QtWidgets import QApplication

    instance = QApplication.instance()
    if instance is None:
        raise AssertionError("Qt semantic drivers require QApplication")
    return instance


def _process_events(application: Any) -> None:
    from PySide6.QtCore import QCoreApplication, QEventLoop

    QCoreApplication.processEvents(
        QEventLoop.ProcessEventsFlag.AllEvents,
        1,
    )


def _observed_value(observe: Callable[[], Any] | None) -> Any:
    if observe is None:
        return None
    try:
        return observe()
    except Exception as error:  # pragma: no cover - diagnostic fallback
        return f"<observe failed: {type(error).__name__}: {error}>"


_MODAL_DIALOG_TIMEOUT_MS = 15_000
# The caller's own wait must outlive the answerer, so a dialog that never
# appears reports the answerer's diagnostic (and the dialogs it did observe)
# instead of a bare outer timeout.
_MODAL_DIALOG_WAIT_MS = _MODAL_DIALOG_TIMEOUT_MS + 2_000
_MODAL_DIALOG_POLL_MS = 5


class _ModalDialogAnswer:
    """Answer the one real modal dialog this user gesture is about to open.

    ``arm`` must run before the gesture. The answer is polled on a wall-clock
    timer rather than an attempt budget: a gesture pumps unrelated Qt events
    between arming and the dialog appearing, and an attempt budget spent on
    those turns leaves ``QDialog.exec()`` running its nested loop forever - a
    hang with no test failure.

    Ownership is decided before anything is clicked, typed or rejected:

    * a dialog that already existed when ``arm`` ran is not this gesture's
      dialog and is never answered;
    * the dialog must belong to the window that owns the gesture (``owner``
      or one of its ancestors), so another window's prompt is left alone;
    * only a positively identified dialog is ever rejected, which is what
      ends the nested loop after a failed answer. A target that never appears,
      or an unrelated dialog, is never closed to "unlock" the caller: the
      bounded wait keeps polling until its deadline and then fails.

    The per-test process watchdog in ``tests/ui/conftest.py`` stays the final
    protection for a nested loop this class never owned.
    """

    def __init__(
        self,
        *,
        description: str,
        find: Callable[[], Any],
        answer: Callable[[Any], None],
        owner: Any | None = None,
        timeout_ms: int = _MODAL_DIALOG_TIMEOUT_MS,
    ) -> None:
        if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int):
            raise TypeError("timeout_ms must be an integer")
        if timeout_ms <= 0:
            raise ValueError("timeout_ms must be positive")
        self.description = description
        self._find = find
        self._answer = answer
        self._owner = owner
        self._timeout_ms = timeout_ms
        self.finished = False
        self.error: BaseException | None = None
        self.poll_attempts = 0
        self.empty_polls = 0
        self._armed = False
        self._deadline = 0.0
        self._dialogs_at_arm: list[Any] = []
        self._owned_dialog: Any | None = None

    def arm(self) -> None:
        from PySide6.QtCore import QTimer

        if self._armed:
            raise AssertionError(
                f"{self.description} answerer is already armed"
            )
        self._armed = True
        # Hold the wrappers so identity comparison keeps working: a dialog
        # that is already visible belongs to an earlier interaction.
        self._dialogs_at_arm = _visible_dialogs()
        self._deadline = time.monotonic() + self._timeout_ms / 1_000
        QTimer.singleShot(0, self._poll)

    def observe(self) -> str:
        if self.error is not None:
            return str(self.error)
        if self.finished:
            return "answered"
        return f"waiting ({self.poll_attempts} polls)"

    def raise_error(self) -> None:
        if self.error is not None:
            raise self.error

    def stop(self) -> None:
        """Stop polling without answering anything.

        The caller uses this on every exit path, including a gesture that
        raised: a poller left behind would answer a prompt that belongs to a
        later operation, and nothing here is rejected (an unrelated dialog must
        never be closed to unblock a caller).
        """

        self.finished = True

    def _poll(self) -> None:
        from PySide6.QtCore import QTimer

        if self.finished:
            return
        self.poll_attempts += 1
        dialog = self._candidate()
        if dialog is not None:
            self._answer_dialog(dialog)
            return
        self.empty_polls += 1
        if time.monotonic() >= self._deadline:
            self._fail(f"{self.description} did not appear")
            return
        QTimer.singleShot(_MODAL_DIALOG_POLL_MS, self._poll)

    def _candidate(self) -> Any | None:
        """The visible dialog this gesture owns, or ``None``."""

        try:
            dialog = self._find()
        except RuntimeError as error:
            # A wrapper whose C++ object is already gone is not a candidate;
            # anything else is a real error.
            if not _is_deleted_qt_object_error(error):
                raise
            return None
        if dialog is None:
            return None
        if any(dialog is existing for existing in self._dialogs_at_arm):
            return None
        if not _dialog_belongs_to(dialog, self._owner):
            return None
        return dialog

    def _answer_dialog(self, dialog: Any) -> None:
        self._owned_dialog = dialog
        try:
            self._answer(dialog)
        except AssertionError as error:
            self._close_with_failure(
                AssertionError(f"{self.description}: {error}")
            )
            return
        except Exception as error:  # noqa: BLE001 - must still close the loop
            # A real error ends the nested loop too, and `raise_error` re-raises
            # it with its original type instead of hiding it in a timeout.
            self._close_with_failure(error)
            return
        if _dialog_is_shown(dialog):
            self._close_with_failure(
                AssertionError(
                    f"{self.description} is still open after the answer"
                )
            )
            return
        self.finished = True

    def _fail(self, message: str) -> None:
        self._close_with_failure(AssertionError(message))

    def _close_with_failure(self, error: BaseException) -> None:
        if isinstance(error, AssertionError):
            self.error = AssertionError(f"{error} ({self._observed()})")
        else:
            self.error = error
        self.finished = True
        dialog = self._owned_dialog
        if dialog is None:
            # No dialog was ever identified as this gesture's, so nothing may
            # be rejected: an unrelated prompt must not be closed to unblock
            # the caller.
            return
        if _dialog_is_shown(dialog):
            # The gesture is blocked inside this dialog's nested loop, so
            # rejecting the identified dialog is the only way to return.
            _reject_dialog(dialog)

    def _observed(self) -> str:
        from PySide6.QtWidgets import QApplication

        application = QApplication.instance()
        if application is None:
            return "no QApplication"
        visible = [
            _widget_label(widget)
            for widget in application.topLevelWidgets()
            if _is_visible_dialog(widget)
        ]
        return (
            f"active modal: {_widget_label(application.activeModalWidget())}; "
            f"visible dialogs: {visible}; polls: {self.poll_attempts} "
            f"({self.empty_polls} without a candidate)"
        )


def _widget_label(widget: Any) -> str:
    """A short diagnostic label for a widget, tolerating a deleted object."""

    if widget is None:
        return "None"
    try:
        return f"{type(widget).__name__}/{widget.objectName()}"
    except RuntimeError as error:
        if not _is_deleted_qt_object_error(error):
            raise
        return f"{type(widget).__name__}/<deleted>"


def _visible_dialogs() -> list[Any]:
    from PySide6.QtWidgets import QApplication

    return [
        widget
        for widget in QApplication.topLevelWidgets()
        if _is_visible_dialog(widget)
    ]


def _is_visible_dialog(widget: Any) -> bool:
    """Whether a top-level widget is a shown ``QDialog``.

    A Python wrapper whose C++ object is already gone must not raise here:
    late callbacks run during teardown.
    """

    from PySide6.QtWidgets import QDialog

    if not isinstance(widget, QDialog):
        return False
    return _dialog_is_shown(widget)


def _dialog_is_shown(dialog: Any) -> bool:
    try:
        return bool(dialog.isVisible())
    except RuntimeError as error:
        if _is_deleted_qt_object_error(error):
            return False
        raise


def _dialog_belongs_to(dialog: Any, owner: Any | None) -> bool:
    """Whether the dialog is parented to the widget window owning a gesture.

    Production prompts are parented to the Workspace window, so walking the
    dialog's parent chain is what separates this gesture's prompt from an
    unrelated one. Without an owner every dialog passes, which callers that
    drive a single standalone dialog rely on.
    """

    if owner is None:
        return True
    parent = dialog.parentWidget()
    while parent is not None:
        if parent is owner:
            return True
        parent = parent.parentWidget()
    return False


def _reject_dialog(dialog: Any) -> None:
    try:
        dialog.reject()
    except RuntimeError as error:
        if not _is_deleted_qt_object_error(error):
            raise


def _click_dialog_button(dialog: Any, object_name: str) -> None:
    """Click one real message-dialog action button."""

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton

    button = dialog.findChild(QPushButton, object_name)
    if button is None:
        raise AssertionError(f"dialog has no {object_name!r} button")
    if not button.isVisible() or not button.isEnabled():
        raise AssertionError(
            f"dialog button {object_name!r} is not clickable "
            f"(visible={button.isVisible()}, enabled={button.isEnabled()})"
        )
    QTest.mouseClick(
        button,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        _clickable_center(button),
    )


class _InputDialogAnswer(_ModalDialogAnswer):
    """Answer the next real ``QInputDialog`` text prompt of one gesture.

    A prompt can be shown before it becomes the active modal widget, so the
    visible top-level prompts are searched as a fallback instead of treating
    the first ``None`` as "never appears". The inherited ownership check still
    decides whether a found prompt may be answered at all.
    """

    def __init__(
        self,
        *,
        description: str,
        value: str | None,
        accept: bool,
        owner: Any | None = None,
        timeout_ms: int = _MODAL_DIALOG_TIMEOUT_MS,
    ) -> None:
        self._value = value
        self._accept = accept
        super().__init__(
            description=description,
            find=_find_input_dialog,
            answer=self._answer_input_dialog,
            owner=owner,
            timeout_ms=timeout_ms,
        )

    def _answer_input_dialog(self, dialog: Any) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit

        editor = dialog.findChild(QLineEdit)
        if editor is None:
            raise AssertionError("the prompt has no text editor")
        editor.setFocus()
        if not self._accept:
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
            return
        editor.selectAll()
        if self._value:
            QTest.keyClicks(editor, self._value)
        QTest.keyClick(editor, Qt.Key.Key_Return)


def _find_input_dialog() -> Any:
    from PySide6.QtWidgets import QApplication, QInputDialog

    dialog = QApplication.activeModalWidget()
    if isinstance(dialog, QInputDialog):
        return dialog
    return next(
        (
            widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, QInputDialog) and widget.isVisible()
        ),
        None,
    )


class _ChainedDialogAnswer(_ModalDialogAnswer):
    """Answer an ordered chain of real message dialogs raised by one gesture.

    Closing unsaved work with an explicit Discard raises a second confirmation
    (keep or delete the recovery copies) while the first one is unwinding. Each
    dialog is answered exactly once, in order, and polling stops as soon as the
    caller's ``until`` predicate reports the gesture's terminal state.
    """

    def __init__(
        self,
        *,
        description: str,
        buttons: tuple[str, ...],
        until: Callable[[], bool],
        owner: Any | None = None,
        timeout_ms: int = _MODAL_DIALOG_TIMEOUT_MS,
    ) -> None:
        if not buttons:
            raise ValueError("a dialog chain needs at least one answer")
        self._buttons = buttons
        self._until = until
        self.answered: list[str] = []
        super().__init__(
            description=description,
            find=_find_message_dialog,
            answer=self._answer_dialog,
            owner=owner,
            timeout_ms=timeout_ms,
        )

    def _poll(self) -> None:
        from PySide6.QtCore import QTimer

        if self.finished:
            return
        if self._until():
            self.finished = True
            return
        self.poll_attempts += 1
        dialog = self._candidate()
        if dialog is not None:
            self._answer_dialog(dialog)
            return
        self.empty_polls += 1
        if time.monotonic() >= self._deadline:
            self._fail(f"{self.description} did not appear")
            return
        QTimer.singleShot(_MODAL_DIALOG_POLL_MS, self._poll)

    def _answer_dialog(self, dialog: Any) -> None:
        from PySide6.QtCore import QTimer

        index = len(self.answered)
        if index >= len(self._buttons):
            self._close_with_failure(
                AssertionError(
                    f"{self.description} raised an unexpected extra dialog"
                )
            )
            return
        object_name = self._buttons[index]
        self._owned_dialog = dialog
        try:
            _click_dialog_button(dialog, object_name)
        except AssertionError as error:
            self._close_with_failure(
                AssertionError(f"{self.description}: {error}")
            )
            return
        except Exception as error:  # noqa: BLE001 - must still close the loop
            self._close_with_failure(error)
            return
        if _dialog_is_shown(dialog):
            self._close_with_failure(
                AssertionError(
                    f"{self.description} is still open after the answer"
                )
            )
            return
        self.answered.append(object_name)
        self._owned_dialog = None
        if len(self.answered) >= len(self._buttons):
            self.finished = True
            return
        QTimer.singleShot(_MODAL_DIALOG_POLL_MS, self._poll)


def _find_message_dialog() -> Any:
    from PySide6.QtWidgets import QApplication, QDialog

    dialog = QApplication.activeModalWidget()
    if isinstance(dialog, QDialog) and dialog.objectName() == (
        "movix-message-dialog"
    ):
        return dialog
    return next(
        (
            widget
            for widget in QApplication.topLevelWidgets()
            if isinstance(widget, QDialog)
            and widget.objectName() == "movix-message-dialog"
            and widget.isVisible()
        ),
        None,
    )


def _clickable_center(widget: Any) -> Any:
    """The point a real pointer can press: the middle of the painted part.

    A control inside a scrolled strip can be clipped by its viewport, and Qt
    then refuses a press that lands outside the part the user can see. Clicking
    the geometric center of a half-hidden tab would therefore never reach it,
    while the pointer can only hit what is drawn. The visible part only differs
    from the whole widget when the control is really clipped.
    """

    rect = widget.rect()
    visible = widget.visibleRegion().boundingRect()
    if visible.isEmpty():
        return rect.center()
    shown = rect.intersected(visible)
    return rect.center() if shown.isEmpty() else shown.center()


def wait_for(
    predicate: Callable[[], bool],
    *,
    description: str,
    observe: Callable[[], Any] | None = None,
    timeout_ms: int = 5_000,
    application: Any | None = None,
) -> None:
    """Pump Qt events until a semantic condition is true or times out."""

    if not callable(predicate):
        raise TypeError("predicate must be callable")
    if not isinstance(description, str) or not description:
        raise ValueError("description must be a non-empty string")
    if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int):
        raise TypeError("timeout_ms must be an integer")
    if timeout_ms <= 0:
        raise ValueError("timeout_ms must be positive")

    application = _application(application)
    deadline = time.monotonic() + timeout_ms / 1_000
    last_observed = _observed_value(observe)
    while True:
        _process_events(application)
        if predicate():
            _process_events(application)
            return
        last_observed = _observed_value(observe)
        if time.monotonic() >= deadline:
            raise SemanticUiTimeout(
                f"Timed out waiting for {description} after {timeout_ms} ms; "
                f"last observed: {last_observed!r}"
            )
        # PySide keeps the GIL across ``processEvents``, so a tight loop can
        # starve the background media-observation owner long enough that its
        # queued delivery never lands. Yield briefly before the bounded retry;
        # the predicate still owns the final wait condition.
        time.sleep(0.001)


def close_workspace_preview_runtimes(window: Any) -> None:
    """Stop the Preview decode workers of a test-owned Workspace window.

    Tests drop their ``WorkspaceWindow`` with ``deleteLater`` rather than the
    user-facing Exit transaction.  Its per-tab Preview runtimes own decode
    ``QThread`` workers, and if they are not stopped the thread outlives the
    window; Qt then aborts at interpreter shutdown with ``QThread: Destroyed
    while thread is still running`` (Windows ``0xC0000409``).  Closing each
    runtime through its owner ``close()`` mirrors the production Preview close
    order and never mutates Project, history, dirty or revision.
    """

    for runtime in _tab_runtimes(window):
        _safe_close(getattr(runtime, "preview_runtime", None))


def _tab_runtimes(window: Any) -> tuple[Any, ...]:
    runtimes = getattr(window, "_tabs_by_id", None)
    if not runtimes:
        return ()
    return tuple(runtimes.values())


def _safe_close(owner: Any) -> None:
    """Close one runtime owner, tolerating only a destroyed Qt wrapper.

    A test can drop its window with ``deleteLater`` and keep pumping events, so
    a runtime's Python wrapper may outlive its C++ object.  Any other ``close``
    failure (for example a decode thread that refused to stop) must propagate:
    silently ignoring it would let a leaked worker pass the suite and abort at
    interpreter exit.
    """

    if owner is None:
        return
    try:
        close = getattr(owner, "close", None)
        if callable(close):
            close()
    except RuntimeError as error:
        if not _is_deleted_qt_object_error(error):
            raise


def _is_deleted_qt_object_error(error: RuntimeError) -> bool:
    """Match Shiboken's error for a Python wrapper whose C++ object is gone."""

    text = str(error)
    return "Internal C++ object" in text and "already deleted" in text


class QtSemanticDriver:
    """Common object lookup, event pumping, and QWidget pointer actions."""

    def __init__(self, root: Any, *, application: Any | None = None) -> None:
        if root is None:
            raise ValueError("root must not be None")
        self.root = root
        self.application = _application(application)

    def find_child(
        self,
        object_type: type[Any],
        object_name: str,
        *,
        semantic: str | None = None,
    ) -> Any:
        child = self.root.findChild(object_type, object_name)
        if child is None:
            label = semantic or object_name
            root_name = self.root.objectName() or type(self.root).__name__
            raise AssertionError(
                f"Could not find {label!r} ({object_name!r}) "
                f"under {root_name!r}"
            )
        return child

    def process_events(self) -> None:
        _process_events(self.application)

    def wait_for(
        self,
        predicate: Callable[[], bool],
        *,
        description: str,
        observe: Callable[[], Any] | None = None,
        timeout_ms: int = 5_000,
    ) -> None:
        wait_for(
            predicate,
            description=description,
            observe=observe,
            timeout_ms=timeout_ms,
            application=self.application,
        )

    def _reveal_monitor(self) -> None:
        """Reach a hidden monitor through the real Source/Program switch."""
        from PySide6.QtWidgets import QToolButton

        segment = getattr(self, "_monitor_segment", None)
        if segment is None or self.root.isVisible():
            return
        parent = self.root.parentWidget()
        while parent is not None:
            button = parent.findChild(
                QToolButton, f"movix-monitor-segment-{segment}"
            )
            if button is not None and button.isVisible():
                self._click_widget(
                    button, description=f"{segment} monitor switch"
                )
                return
            parent = parent.parentWidget()

    def _click_widget(
        self,
        widget: Any,
        *,
        description: str,
        position: Any | None = None,
    ) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self._reveal_inspector(widget)
        if not widget.isVisible():
            # A monitor action includes navigating to that monitor. Inspector
            # controls already visible outside it do not change the player.
            from PySide6.QtWidgets import QToolButton

            if not (
                isinstance(widget, QToolButton)
                and widget.objectName().startswith("movix-monitor-segment-")
            ):
                self._reveal_monitor()
        if not widget.isVisible():
            raise AssertionError(f"{description} is not visible")
        if not widget.isEnabled():
            raise AssertionError(f"{description} is not enabled")
        self._scroll_to_widget(widget, description=description)
        if position is None:
            position = _clickable_center(widget)
        QTest.mouseClick(
            widget,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            position,
        )
        self.process_events()

    def _reveal_inspector(self, widget: Any) -> None:
        """Navigate a property page using its real, keyboard-driven chooser."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QToolButton

        ancestor = widget
        key = None
        while ancestor is not None:
            key = key or ancestor.property("inspectorPage")
            if ancestor.objectName() == "movix-context-inspector":
                if key is None:
                    return
                button = ancestor.findChild(
                    QToolButton, f"movix-inspector-category-{key}"
                )
                if button is None or button.isChecked():
                    return
                if not button.isVisibleTo(ancestor):
                    return
                QTest.mouseClick(button, Qt.MouseButton.LeftButton)
                self.process_events()
                return
            ancestor = ancestor.parentWidget()

    def layout_violations(self) -> tuple[str, ...]:
        """Observe containment and separation of native layout children.

        Stacks, scroll viewports, the documented preview status overlay and
        the floating assistant entry have their own geometry semantics and are
        deliberately excluded from the overlap rule. The entry is a small
        overlay on purpose: it is the one control that is allowed to sit above
        the editing columns, and it is always fully inside its page.
        """
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import (
            QAbstractScrollArea,
            QStackedWidget,
            QWidget,
        )

        self.process_events()
        findings = []
        for parent in [self.root, *self.root.findChildren(QWidget)]:
            if not parent.isVisible() or parent.layout() is None:
                continue
            if isinstance(parent, (QStackedWidget, QAbstractScrollArea)):
                continue
            name = parent.objectName() or type(parent).__name__
            children = [
                child for child in parent.findChildren(
                    QWidget,
                    options=Qt.FindChildOption.FindDirectChildrenOnly,
                ) if child.isVisible() and not child.isWindow()
            ]
            for child in children:
                if not parent.rect().contains(child.geometry()):
                    findings.append(
                        f"{name}: {child.objectName()} "
                        f"{child.geometry().getRect()} outside "
                        f"{parent.rect().getRect()}"
                    )
            if name == "movix-preview-stage":
                continue
            floating = {
                child for child in children
                if child.objectName() == "movix-assistant-entry"
            }
            for index, child in enumerate(children):
                for other in children[index + 1:]:
                    if child in floating or other in floating:
                        continue
                    overlap = child.geometry().intersected(other.geometry())
                    if overlap.width() > 0 and overlap.height() > 0:
                        findings.append(
                            f"{name}: {child.objectName()} overlaps "
                            f"{other.objectName()} by {overlap.getRect()}"
                        )
        return tuple(findings)

    def slider(self, object_name: str) -> Any:
        """Return one real slider by its stable object name."""

        from PySide6.QtWidgets import QSlider

        return self.find_child(
            QSlider, object_name, semantic=f"slider {object_name}"
        )

    def _slider_handle_rect(self, widget: Any) -> Any:
        """Return the style's handle rectangle for one slider."""

        return self._slider_sub_control(widget, handle=True)

    def _slider_groove_rect(self, widget: Any) -> Any:
        """Return the style's groove rectangle for one slider."""

        return self._slider_sub_control(widget, handle=False)

    def _slider_sub_control(self, widget: Any, *, handle: bool) -> Any:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QStyle, QStyleOptionSlider

        option = QStyleOptionSlider()
        option.initFrom(widget)
        option.orientation = Qt.Orientation.Horizontal
        option.minimum = widget.minimum()
        option.maximum = widget.maximum()
        option.sliderPosition = widget.sliderPosition()
        option.sliderValue = widget.value()
        option.singleStep = widget.singleStep()
        option.pageStep = widget.pageStep()
        control = (
            QStyle.SubControl.SC_SliderHandle
            if handle
            else QStyle.SubControl.SC_SliderGroove
        )
        return widget.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, option, control, widget
        )

    def _slider_point(self, object_name: str, fraction: float) -> Any:
        """Map one 0..1 fraction onto the real groove, excluding the handle."""

        from PySide6.QtCore import QPoint

        widget = self.slider(object_name)
        self._reveal_inspector(widget)
        self._scroll_to_widget(widget, description=object_name)
        handle = self._slider_handle_rect(widget)
        groove = self._slider_groove_rect(widget)
        # Mirror the style's own mapping so a press at the current value lands
        # exactly on the handle and never becomes a groove page step.
        span = max(1, groove.width() - handle.width())
        clamped = max(0.0, min(1.0, fraction))
        x = groove.left() + handle.width() // 2 + round(clamped * span)
        return widget, QPoint(x, handle.center().y())

    def press_slider(
        self, object_name: str, *, fraction: float | None = None,
    ) -> None:
        """Begin a real pointer drag on one slider handle.

        Pressing the handle itself (the default) keeps the slider value, so the
        gesture starts from the accepted value instead of a groove page step.
        """

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        widget = self.slider(object_name)
        if fraction is None:
            self._reveal_inspector(widget)
            self._scroll_to_widget(widget, description=object_name)
            self.process_events()
            handle = self._slider_handle_rect(widget)
            if handle.isNull():
                raise AssertionError(
                    f"slider {object_name} has no handle geometry"
                )
            widget, point = widget, handle.center()
        else:
            widget, point = self._slider_point(object_name, fraction)
        QTest.mousePress(
            widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def move_slider(self, object_name: str, *, fraction: float) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        widget, point = self._slider_point(object_name, fraction)
        QTest.mouseMove(widget, point)
        self.process_events()

    def release_slider(self, object_name: str, *, fraction: float) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        widget, point = self._slider_point(object_name, fraction)
        QTest.mouseRelease(
            widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def drag_slider(self, object_name: str, *, fraction: float) -> None:
        """Press the handle, drag to a fraction and release with real input."""

        self.press_slider(object_name)
        self.move_slider(object_name, fraction=fraction)
        self.release_slider(object_name, fraction=fraction)

    def slider_value(self, object_name: str) -> int:
        return int(self.slider(object_name).value())

    def focus_slider(self, object_name: str) -> None:
        """Focus one slider through a real pointer press on its handle centre."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        widget = self.slider(object_name)
        self._reveal_inspector(widget)
        self._scroll_to_widget(widget, description=object_name)
        self.process_events()
        handle = self._slider_handle_rect(widget)
        if handle.isNull():
            raise AssertionError(f"slider {object_name} has no handle geometry")
        center = handle.center()
        QTest.mousePress(
            widget, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, center,
        )
        self.process_events()
        QTest.mouseRelease(
            widget, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, center,
        )
        self.process_events()
        if not widget.hasFocus():
            raise AssertionError(f"slider {object_name} did not take focus")

    def release_slider_current(self, object_name: str) -> None:
        """Release a slider press without moving it."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        widget = self.slider(object_name)
        span = widget.maximum() - widget.minimum()
        fraction = (
            0.0 if span <= 0
            else (widget.value() - widget.minimum()) / span
        )
        widget, point = self._slider_point(object_name, fraction)
        QTest.mouseRelease(
            widget, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def press_slider_key(
        self, object_name: str, key: str, *, repeats: int = 1,
    ) -> None:
        """Send one real key sequence to a focused slider."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        names = {
            "left": Qt.Key.Key_Left,
            "right": Qt.Key.Key_Right,
            "up": Qt.Key.Key_Up,
            "down": Qt.Key.Key_Down,
            "home": Qt.Key.Key_Home,
            "end": Qt.Key.Key_End,
            "pageup": Qt.Key.Key_PageUp,
            "pagedown": Qt.Key.Key_PageDown,
        }
        widget = self.slider(object_name)
        if not widget.hasFocus():
            self.focus_slider(object_name)
        for _ in range(repeats):
            QTest.keyClick(widget, names[key])
        self.process_events()

    def wheel_slider(
        self, object_name: str, *, notches: int = 1, up: bool = True,
    ) -> None:
        """Send one real wheel event over a slider."""

        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtWidgets import QApplication

        widget = self.slider(object_name)
        self._reveal_inspector(widget)
        self._scroll_to_widget(widget, description=object_name)
        center = self._slider_handle_rect(widget).center()
        delta = 120 if up else -120
        for _ in range(max(1, notches)):
            event = QWheelEvent(
                QPointF(center),
                QPointF(widget.mapToGlobal(center)),
                QPoint(0, 0),
                QPoint(0, delta),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            QApplication.sendEvent(widget, event)
        self.process_events()

    def click_slider_groove(self, object_name: str, *, forward: bool = True) -> None:
        """Click the groove just beside the handle so the style pages once."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        widget = self.slider(object_name)
        self._reveal_inspector(widget)
        self._scroll_to_widget(widget, description=object_name)
        self.process_events()
        handle = self._slider_handle_rect(widget)
        if handle.isNull():
            raise AssertionError(f"slider {object_name} has no handle geometry")
        margin = max(6, handle.width() // 2 + 4)
        if forward and handle.right() + margin < widget.width() - 1:
            x = handle.right() + margin
        elif not forward and handle.left() - margin > 0:
            x = handle.left() - margin
        elif handle.left() - margin > 0:
            x = handle.left() - margin
        else:
            x = min(widget.width() - 2, handle.right() + margin)
        before = widget.value()
        QTest.mouseClick(
            widget,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(x, handle.center().y()),
        )
        self.process_events()
        if widget.value() == before:
            raise AssertionError(
                f"slider {object_name} groove click at x={x} did not page"
            )

    def escape_slider(self, object_name: str) -> None:
        """Cancel a pending slider operation with a real Escape key."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(self.slider(object_name), Qt.Key.Key_Escape)
        self.process_events()

    def slider_field_state(self, object_name: str) -> tuple[bool, bool]:
        """Return ``(dragging, pending_discrete)`` for one slider field."""

        field = self.slider(object_name).parentWidget()
        return bool(field.is_dragging()), bool(field.has_pending_operation())

    def escape_slider_drag(self, object_name: str) -> None:
        """Cancel an in-flight slider gesture with a real Escape key."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        widget = self.slider(object_name)
        QTest.keyClick(widget, Qt.Key.Key_Escape)
        self.process_events()

    def _scroll_to_widget(self, widget: Any, *, description: str) -> None:
        """Expose controls through real scrollbar keyboard actions."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QScrollArea

        ancestor = widget.parentWidget()
        while ancestor is not None:
            if isinstance(ancestor, QScrollArea):
                viewport = ancestor.viewport()
                center = widget.rect().center()
                axes = (
                    (ancestor.verticalScrollBar(), "y", viewport.height()),
                    (ancestor.horizontalScrollBar(), "x", viewport.width()),
                )
                for bar, coordinate, extent in axes:
                    def is_inside() -> bool:
                        point = widget.mapTo(viewport, center)
                        return 0 <= getattr(point, coordinate)() < extent

                    if not is_inside():
                        QTest.keyClick(bar, Qt.Key.Key_Home)
                        self.process_events()
                        limit = 2 + bar.maximum() // max(1, bar.pageStep())
                        for _ in range(limit):
                            if is_inside():
                                break
                            before = bar.value()
                            QTest.keyClick(bar, Qt.Key.Key_PageDown)
                            self.process_events()
                            if bar.value() == before:
                                raise AssertionError(
                                    f"{description} is outside its viewport"
                                )
                        else:
                            raise AssertionError(
                                f"{description} could not be scrolled into view"
                            )
            ancestor = ancestor.parentWidget()


class WorkspaceDriver(QtSemanticDriver):
    """Drive the visible Workspace tab surface by pointer actions."""

    def __init__(self, window: Any, *, application: Any | None = None) -> None:
        super().__init__(window, application=application)
        from PySide6.QtWidgets import QTabBar, QTabWidget

        self._tabs = self.find_child(
            QTabWidget,
            "movix-project-tabs",
            semantic="project tabs",
        )
        self._tab_bar = self.find_child(
            QTabBar,
            "movix-project-tab-bar",
            semantic="project tab bar",
        )

    def save_current_project(self) -> None:
        """Save an existing document through the Workspace keyboard command."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(
            self.root, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier
        )
        self.process_events()

    def open_library_section(
        self, section: str, *, keyboard: bool = False,
    ) -> None:
        """Choose one feature tab through the real horizontal navigation."""
        from PySide6.QtWidgets import QToolButton

        button = self._tabs.currentWidget().findChild(
            QToolButton, f"movix-rail-entry-{section}"
        )
        if button is None:
            raise AssertionError(f"missing library section: {section}")
        if keyboard:
            from PySide6.QtCore import Qt
            from PySide6.QtTest import QTest

            QTest.keyClick(button, Qt.Key.Key_Space)
        else:
            self._click_widget(button, description=f"{section} library tab")
        self.wait_for(button.isChecked, description="library tab selected")

    def open_inspector_page(self, key: str) -> None:
        """Choose an independent properties page through the visible chooser."""
        from PySide6.QtWidgets import QToolButton, QWidget

        inspector = self._tabs.currentWidget().findChild(
            QWidget, "movix-context-inspector"
        )
        if inspector is None:
            raise AssertionError("missing Inspector category navigation")
        button = inspector.findChild(
            QToolButton, f"movix-inspector-category-{key}"
        )
        if button is None:
            raise AssertionError(f"unknown Inspector page: {key}")
        self._click_widget(button, description=f"{key} properties category")
        self.wait_for(
            lambda: inspector.current_page() == key,
            description=f"{key} properties page",
        )

    def inspector_category_buttons(self) -> dict[str, Any]:
        """Return the visible Inspector categories by their stable key."""
        from PySide6.QtWidgets import QToolButton, QWidget

        inspector = self._tabs.currentWidget().findChild(
            QWidget, "movix-context-inspector"
        )
        if inspector is None:
            raise AssertionError("missing Inspector category navigation")
        buttons = inspector.findChildren(QToolButton)
        return {
            button.objectName().removeprefix("movix-inspector-category-"): (
                button
            )
            for button in buttons
            if button.objectName().startswith("movix-inspector-category-")
        }

    def inspector_visible_categories(self) -> tuple[str, ...]:
        """Return the categories the current object context really offers."""
        from PySide6.QtWidgets import QWidget

        inspector = self._tabs.currentWidget().findChild(
            QWidget, "movix-context-inspector"
        )
        if inspector is None:
            raise AssertionError("missing Inspector category navigation")
        self.process_events()
        return tuple(
            key for key, button
            in self.inspector_category_buttons().items()
            if button.isVisibleTo(inspector)
        )

    def press_undo_shortcut(self) -> None:
        """Send the real window Undo shortcut."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(self.root.window(), Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.process_events()

    def press_redo_shortcut(self) -> None:
        """Send the real window Redo shortcut."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(
            self.root.window(),
            Qt.Key.Key_Z,
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.ShiftModifier,
        )
        self.process_events()

    def inspector_context_text(self) -> str:
        """Return the Inspector's current object-context sentence."""

        from PySide6.QtWidgets import QLabel, QWidget

        inspector = self._tabs.currentWidget().findChild(
            QWidget, "movix-context-inspector"
        )
        if inspector is None:
            raise AssertionError("missing Inspector category navigation")
        label = inspector.findChild(QLabel, "movix-inspector-context")
        if label is None:
            raise AssertionError("missing Inspector context label")
        return label.text() if label.isVisible() else ""

    def open_shortcut_reference(self, handler: Any = None) -> None:
        """Open the keyboard reference through the real Product menu entry.

        The reference is window-modal, so the caller supplies an
        ``handler(dialog)`` that observes it through real widgets; the dialog is
        then dismissed with a real Escape key before this call returns.
        """

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        window = self.root.window()
        chrome = window._window_chrome
        product_menu = chrome.product_menu
        action = window._shortcut_reference_action

        def trigger() -> None:
            QTest.mouseClick(
                chrome.titlebar.product_menu_button, Qt.MouseButton.LeftButton
            )
            self.wait_for(
                lambda: product_menu.isVisible(),
                description="Product menu to open",
            )
            point = QPoint(product_menu.actionGeometry(action).center())
            QTest.mouseMove(product_menu, point)
            QTest.mouseClick(
                product_menu,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                point,
            )

        self._run_modal_reference(handler, trigger)

    def open_shortcut_reference_by_key(self, handler: Any = None) -> None:
        """Open the keyboard reference with the real window shortcut."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        window = self.root.window()

        def trigger() -> None:
            QTest.keyClick(window, Qt.Key.Key_F1)

        self._run_modal_reference(handler, trigger)

    def _run_modal_reference(self, handler: Any, trigger: Any) -> None:
        from PySide6.QtCore import QTimer, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        observed: dict[str, object] = {}

        def observe(remaining: int = 400) -> None:
            dialog = QApplication.activeModalWidget()
            if dialog is None:
                # Pointer delivery can spin the loop before the dialog's own
                # event loop starts; keep asking with real timers.
                if remaining > 0:
                    QTimer.singleShot(5, lambda: observe(remaining - 1))
                return
            try:
                if handler is not None:
                    handler(dialog)
            finally:
                if dialog.isVisible():
                    QTest.keyClick(dialog, Qt.Key.Key_Escape)
                    self.process_events()
                observed["closed"] = True

        QTimer.singleShot(0, observe)
        trigger()
        self.process_events()
        self.wait_for(
            lambda: observed.get("closed") is True,
            description="keyboard reference to close",
        )
        self.wait_for(
            lambda: QApplication.activeModalWidget() is None,
            description="no modal dialog left open",
        )

    def open_lut_panel(self) -> None:
        """Reveal the creative LUT inspector through its feature-library card."""

        self.open_library_tool("color", "lut")

    def open_library_tool(self, section: str, tool: str) -> None:
        """Select a discovery card using its stable tool identity."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QListWidget

        self.open_library_section(section)
        grid = self._tabs.currentWidget().findChild(
            QListWidget, "movix-library-cards"
        )
        for index in range(grid.count()):
            item = grid.item(index)
            if item.data(Qt.ItemDataRole.UserRole) == tool:
                grid.scrollToItem(item)
                self.process_events()
                QTest.mouseClick(
                    grid.viewport(), Qt.MouseButton.LeftButton,
                    pos=grid.visualItemRect(item).center(),
                )
                self.process_events()
                return
        raise AssertionError(f"missing library tool: {section}/{tool}")

    def library_add_button(self) -> Any:
        """Return the library's single explicit add entry."""

        from PySide6.QtWidgets import QPushButton

        button = self._tabs.currentWidget().findChild(
            QPushButton, "movix-library-add"
        )
        if button is None:
            raise AssertionError("missing library add entry")
        return button

    def open_assistant(self) -> None:
        """Activate the one floating assistant entry of the current tab.

        The entry is the one product entry for the assistant; activating it
        twice must not create a second assistant. A drag uses
        :meth:`drag_assistant_launcher` instead, because a drag must never be
        mistaken for this activation.
        """

        self._click_widget(
            self.assistant_launcher(),
            description="floating assistant entry",
        )

    def assistant_panel(self) -> Any:
        """Return the current tab's one real assistant panel instance."""

        from PySide6.QtWidgets import QWidget

        page = self._tabs.currentWidget()
        panel = page.findChild(QWidget, "movix-assistant-panel")
        if panel is None:
            raise AssertionError("current tab has no assistant panel")
        return panel

    def assistant_windows(self) -> tuple[Any, ...]:
        """Return every floating assistant window under the Workspace."""

        from PySide6.QtWidgets import QWidget

        return tuple(self.root.findChildren(QWidget, "movix-assistant-window"))

    def assistant_window(self) -> Any:
        """Return the current tab's floating assistant window."""

        from PySide6.QtWidgets import QWidget

        windows = self.assistant_windows()
        page = self._tabs.currentWidget()
        for window in windows:
            if window.parentWidget() is page:
                return window
        raise AssertionError("current tab has no assistant window")

    def assistant_button(self, object_name: str) -> Any:
        """Return one assistant control by its stable object name."""

        from PySide6.QtWidgets import QToolButton

        button = self.assistant_panel().findChild(QToolButton, object_name)
        if button is None:
            raise AssertionError(f"missing assistant control: {object_name}")
        return button

    def click_assistant_mode(self) -> None:
        """Switch the assistant between the window and the sidebar."""

        self._click_widget(
            self.assistant_button("movix-assistant-mode-toggle"),
            description="assistant presentation switch",
        )

    def click_assistant_collapse(self) -> None:
        """Collapse the assistant from its own header."""

        self._click_widget(
            self.assistant_button("movix-assistant-collapse"),
            description="assistant collapse",
        )

    def click_assistant_suggestion(self, index: int) -> None:
        """Fill the draft from one writing suggestion."""

        self._click_widget(
            self.assistant_button(f"movix-assistant-suggestion-{index}"),
            description="assistant suggestion",
        )

    def type_assistant_draft(self, text: str) -> None:
        """Type into the assistant draft through real keyboard input."""

        from PySide6.QtWidgets import QPlainTextEdit

        editor = self.assistant_panel().findChild(
            QPlainTextEdit, "movix-assistant-draft"
        )
        if editor is None:
            raise AssertionError("missing assistant draft editor")
        self._replace_editor_text(
            editor,
            text,
            description="assistant draft",
        )

    def assistant_draft_text(self) -> str:
        from PySide6.QtWidgets import QPlainTextEdit

        editor = self.assistant_panel().findChild(
            QPlainTextEdit, "movix-assistant-draft"
        )
        if editor is None:
            raise AssertionError("missing assistant draft editor")
        return editor.toPlainText()

    def assistant_launcher(self) -> Any:
        """Return the one floating assistant entry of the current tab."""

        from PySide6.QtWidgets import QToolButton

        button = self._tabs.currentWidget().findChild(
            QToolButton, "movix-assistant-entry"
        )
        if button is None:
            raise AssertionError("missing floating assistant entry")
        return button

    def assistant_presented(self) -> str:
        """Return the assistant presentation the panel is really shown in."""

        return self._assistant_layout().assistant_presented()

    def assistant_sidebar_space(self) -> tuple[int, int]:
        """Return ``(available, required)`` width for the sidebar column."""

        return self._assistant_layout().assistant_sidebar_space()

    def _assistant_layout(self) -> Any:
        runtime = self.root._current_runtime()
        if runtime is None:
            raise AssertionError("current tab has no workspace layout")
        return runtime.workspace_layout

    def assistant_notice_text(self) -> str:
        """Return the visible fallback notice of the assistant, if any."""

        from PySide6.QtWidgets import QLabel

        notice = self.assistant_panel().findChild(
            QLabel, "movix-assistant-notice"
        )
        if notice is None:
            raise AssertionError("missing assistant notice")
        return notice.text() if notice.isVisible() else ""

    # -- assistant AI settings and conversation -----------------------------

    def _assistant_ai_widget(self, object_name: str, kind: Any) -> Any:
        widget = self.assistant_panel().findChild(kind, object_name)
        if widget is None:
            raise AssertionError(f"missing assistant AI control: {object_name}")
        return widget

    def assistant_ai_entry(self) -> Any:
        """Return the header entry that opens the AI settings page."""

        return self.assistant_button("movix-assistant-ai-settings-toggle")

    def open_assistant_ai_settings(self) -> None:
        self._click_widget(
            self.assistant_ai_entry(),
            description="assistant AI settings entry",
        )

    def assistant_ai_settings_visible(self) -> bool:
        return self.assistant_panel().settings_visible()

    def select_assistant_ai_provider(self, identity: str) -> None:
        """Select a service preset using the settings combo's keyboard path."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._assistant_ai_widget(
            "movix-assistant-ai-provider", QComboBox,
        )
        target = combo.findData(identity)
        if target < 0:
            raise AssertionError(f"unknown assistant provider: {identity}")
        self._click_widget(combo, description="assistant provider preset")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(target):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)

    def toggle_assistant_ai_advanced(self) -> None:
        from PySide6.QtWidgets import QToolButton

        self._click_widget(
            self._assistant_ai_widget(
                "movix-assistant-ai-advanced", QToolButton,
            ),
            description="assistant advanced settings",
        )

    def type_assistant_ai_model(self, text: str) -> None:
        from PySide6.QtWidgets import QComboBox

        combo = self._assistant_ai_widget(
            "movix-assistant-ai-model", QComboBox,
        )
        self._replace_editor_text(
            combo.lineEdit(), text, description="assistant model field",
        )

    def choose_assistant_ai_model(self, query: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        self.type_assistant_ai_model(query)
        combo = self._assistant_ai_widget(
            "movix-assistant-ai-model", QComboBox,
        )
        self.wait_for(
            lambda: combo.completer().popup().isVisible(),
            description="matching assistant models",
        )
        popup = combo.completer().popup()
        index = popup.model().index(0, 0)
        QTest.mouseClick(
            popup.viewport(), Qt.MouseButton.LeftButton,
            pos=popup.visualRect(index).center(),
        )

    def type_assistant_ai_endpoint(self, text: str) -> None:
        from PySide6.QtWidgets import QLineEdit

        self._replace_editor_text(
            self._assistant_ai_widget(
                "movix-assistant-ai-endpoint", QLineEdit
            ),
            text,
            description="assistant endpoint field",
        )

    def type_assistant_ai_api_key(self, text: str) -> None:
        from PySide6.QtWidgets import QLineEdit

        self._replace_editor_text(
            self._assistant_ai_widget(
                "movix-assistant-ai-api-key", QLineEdit
            ),
            text,
            description="assistant API key field",
        )

    def assistant_ai_model_text(self) -> str:
        from PySide6.QtWidgets import QComboBox

        return self._assistant_ai_widget(
            "movix-assistant-ai-model", QComboBox,
        ).currentText()

    def assistant_ai_endpoint_text(self) -> str:
        from PySide6.QtWidgets import QLineEdit

        return self._assistant_ai_widget(
            "movix-assistant-ai-endpoint", QLineEdit
        ).text()

    def assistant_ai_api_key_text(self) -> str:
        from PySide6.QtWidgets import QLineEdit

        return self._assistant_ai_widget(
            "movix-assistant-ai-api-key", QLineEdit
        ).text()

    def assistant_ai_api_key_hidden(self) -> bool:
        from PySide6.QtWidgets import QLineEdit

        return self._assistant_ai_widget(
            "movix-assistant-ai-api-key", QLineEdit
        ).echoMode() is QLineEdit.EchoMode.Password

    def toggle_assistant_ai_api_key_visibility(self) -> None:
        self._click_widget(
            self.assistant_button(
                "movix-assistant-ai-api-key-visibility"
            ),
            description="assistant API key visibility switch",
        )

    def assistant_ai_visibility_text(self) -> str:
        return self.assistant_button(
            "movix-assistant-ai-api-key-visibility"
        ).text()

    def click_assistant_ai_save(self) -> None:
        self._click_widget(
            self.assistant_ai_button("movix-assistant-ai-save"),
            description="assistant AI settings save",
        )

    def click_assistant_ai_delete_key(self) -> None:
        self._click_widget(
            self.assistant_ai_button("movix-assistant-ai-delete-key"),
            description="assistant API key delete",
        )

    def click_assistant_ai_test(self) -> None:
        self._click_widget(
            self.assistant_ai_button("movix-assistant-ai-test"),
            description="assistant connection test",
        )

    def click_assistant_ai_back(self) -> None:
        from PySide6.QtWidgets import QToolButton

        self._click_widget(
            self._assistant_ai_widget(
                "movix-assistant-ai-settings-back", QToolButton
            ),
            description="assistant AI settings back",
        )

    def assistant_ai_button(self, object_name: str) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self._assistant_ai_widget(object_name, QPushButton)

    def assistant_ai_feedback_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        return self._assistant_ai_widget(
            "movix-assistant-ai-feedback", QLabel
        ).text()

    def assistant_ai_key_status_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        return self._assistant_ai_widget(
            "movix-assistant-ai-key-status", QLabel
        ).text()

    def assistant_send_button(self) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self._assistant_ai_widget(
            "movix-assistant-send", QPushButton
        )

    def assistant_cancel_button(self) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self._assistant_ai_widget(
            "movix-assistant-cancel", QPushButton
        )

    def assistant_retry_button(self) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self._assistant_ai_widget(
            "movix-assistant-retry", QPushButton
        )

    def click_assistant_send(self) -> None:
        self._click_widget(
            self.assistant_send_button(),
            description="assistant send",
        )

    def click_assistant_cancel(self) -> None:
        self._click_widget(
            self.assistant_cancel_button(),
            description="assistant stop",
        )

    def click_assistant_retry(self) -> None:
        self._click_widget(
            self.assistant_retry_button(),
            description="assistant retry",
        )

    # -- assistant rough-cut candidate -------------------------------------

    _CANDIDATE_BUTTONS = {
        "preview": "movix-assistant-candidate-preview",
        "apply": "movix-assistant-candidate-apply",
        "reject": "movix-assistant-candidate-reject",
        "regenerate": "movix-assistant-candidate-regenerate",
        "retry": "movix-assistant-candidate-retry",
    }

    def assistant_generate_button(self) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self._assistant_ai_widget(
            "movix-assistant-generate", QPushButton
        )

    def click_assistant_generate(self) -> None:
        self._click_widget(
            self.assistant_generate_button(),
            description="assistant generate rough cut",
        )

    def assistant_incremental_button(self) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self._assistant_ai_widget(
            "movix-assistant-incremental", QPushButton
        )

    def click_assistant_incremental(self) -> None:
        self._click_widget(
            self.assistant_incremental_button(),
            description="assistant suggest timeline edits",
        )

    def assistant_candidate_visible(self) -> bool:
        from PySide6.QtWidgets import QWidget

        view = self.assistant_panel().findChild(
            QWidget, "movix-assistant-candidate"
        )
        if view is None:
            raise AssertionError("missing assistant candidate view")
        return view.isVisible()

    def assistant_candidate_texts(self) -> tuple[str, str, str]:
        """Return the review surface's (title, summary, state) text."""

        from PySide6.QtWidgets import QLabel

        panel = self.assistant_panel()
        texts: list[str] = []
        for name in (
            "movix-assistant-candidate-title",
            "movix-assistant-candidate-summary",
            "movix-assistant-candidate-status",
        ):
            label = panel.findChild(QLabel, name)
            if label is None:
                raise AssertionError(f"missing assistant candidate {name}")
            texts.append(label.text())
        return (texts[0], texts[1], texts[2])

    def assistant_candidate_button(self, action: str) -> Any:
        from PySide6.QtWidgets import QPushButton

        object_name = self._CANDIDATE_BUTTONS[action]
        return self._assistant_ai_widget(object_name, QPushButton)

    def click_assistant_candidate(self, action: str) -> None:
        self._click_widget(
            self.assistant_candidate_button(action),
            description=f"assistant candidate {action}",
        )

    def assistant_candidate_button_state(
        self, action: str
    ) -> tuple[bool, bool]:
        button = self.assistant_candidate_button(action)
        return (button.isVisible(), button.isEnabled())

    # -- assistant representative-frame analysis ---------------------------

    _ANALYSIS_BUTTONS = {
        "confirm": "movix-assistant-analysis-confirm",
        "cancel": "movix-assistant-analysis-cancel",
        "again": "movix-assistant-analysis-again",
        "retry": "movix-assistant-analysis-retry",
        "scene": "movix-assistant-analysis-scene-check",
    }

    def assistant_analyze_button(self) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self._assistant_ai_widget(
            "movix-assistant-analyze-frames", QPushButton
        )

    def click_assistant_analyze(self) -> None:
        self._click_widget(
            self.assistant_analyze_button(),
            description="assistant analyze frames",
        )

    def assistant_analysis_visible(self) -> bool:
        from PySide6.QtWidgets import QWidget

        view = self.assistant_panel().findChild(
            QWidget, "movix-assistant-analysis"
        )
        if view is None:
            raise AssertionError("missing assistant analysis view")
        return view.isVisible()

    def assistant_analysis_texts(self) -> tuple[str, str, str]:
        """Return the analysis surface's (title, summary, state) text."""

        from PySide6.QtWidgets import QLabel

        panel = self.assistant_panel()
        texts: list[str] = []
        for name in (
            "movix-assistant-analysis-title",
            "movix-assistant-analysis-summary",
            "movix-assistant-analysis-status",
        ):
            label = panel.findChild(QLabel, name)
            if label is None:
                raise AssertionError(f"missing assistant analysis {name}")
            texts.append(label.text())
        return (texts[0], texts[1], texts[2])

    def assistant_analysis_text(self) -> str:
        """Return the whole analysis surface text for one practical assert."""

        return "\n".join(self.assistant_analysis_texts())

    def assistant_analysis_button(self, action: str) -> Any:
        from PySide6.QtWidgets import QPushButton

        object_name = self._ANALYSIS_BUTTONS[action]
        return self._assistant_ai_widget(object_name, QPushButton)

    def click_assistant_analysis(self, action: str) -> None:
        self._click_widget(
            self.assistant_analysis_button(action),
            description=f"assistant analysis {action}",
        )

    def assistant_analysis_button_state(
        self, action: str
    ) -> tuple[bool, bool]:
        button = self.assistant_analysis_button(action)
        return (button.isVisible(), button.isEnabled())

    def assistant_analysis_local_buttons(self) -> tuple[Any, ...]:
        """Every "re-analyze this range" action on the result surface."""

        from PySide6.QtWidgets import QPushButton, QWidget

        view = self.assistant_panel().findChild(
            QWidget, "movix-assistant-analysis"
        )
        if view is None:
            raise AssertionError("missing assistant analysis view")
        buttons = view.findChildren(
            QPushButton, "movix-assistant-analysis-local"
        )
        return tuple(button for button in buttons if button.isVisible())

    def click_assistant_analysis_local(self, index: int = 0) -> None:
        buttons = self.assistant_analysis_local_buttons()
        if index >= len(buttons):
            raise AssertionError(
                f"no local re-analysis action at index {index}"
            )
        self._click_widget(
            buttons[index],
            description=f"assistant local re-analysis {index}",
        )

    # -- assistant edit-mode task -------------------------------------------

    _EDIT_TASK_BUTTONS = {
        "start": "movix-assistant-task-start",
        "cancel": "movix-assistant-task-cancel",
        "retry": "movix-assistant-task-retry",
        "regenerate": "movix-assistant-task-regenerate",
        "suggest": "movix-assistant-task-suggest",
        "evidence-allow": "movix-assistant-task-evidence-allow",
        "evidence-refuse": "movix-assistant-task-evidence-refuse",
        "revise": "movix-assistant-task-revise",
    }

    def select_assistant_mode(self, mode: str) -> None:
        """Choose one assistant mode through its visible segmented entry."""

        from PySide6.QtWidgets import QToolButton

        button = self.assistant_panel().findChild(
            QToolButton, f"movix-assistant-mode-{mode}"
        )
        if button is None:
            raise AssertionError(f"unknown assistant mode: {mode}")
        self._click_widget(button, description=f"assistant mode {mode}")
        self.wait_for(
            lambda: button.isChecked(),
            description=f"the assistant mode {mode}",
        )

    def assistant_mode(self) -> str:
        from PySide6.QtWidgets import QToolButton

        for mode in ("chat", "edit", "command"):
            button = self.assistant_panel().findChild(
                QToolButton, f"movix-assistant-mode-{mode}"
            )
            if button is not None and button.isChecked():
                return mode
        return ""

    def assistant_mode_enabled(self) -> bool:
        from PySide6.QtWidgets import QWidget

        container = self.assistant_panel().findChild(
            QWidget, "movix-assistant-mode"
        )
        if container is None:
            raise AssertionError("missing assistant mode control")
        return container.isEnabled()

    def assistant_send_text(self) -> str:
        return self.assistant_send_button().text()

    def assistant_edit_task_visible(self) -> bool:
        from PySide6.QtWidgets import QWidget

        view = self.assistant_panel().findChild(
            QWidget, "movix-assistant-task"
        )
        if view is None:
            raise AssertionError("missing assistant edit-task view")
        return view.isVisible()

    def assistant_edit_task_texts(self) -> tuple[str, str, str]:
        """Return the edit-task surface's (title, summary, state) text."""

        from PySide6.QtWidgets import QLabel

        panel = self.assistant_panel()
        texts: list[str] = []
        for name in (
            "movix-assistant-task-title",
            "movix-assistant-task-summary",
            "movix-assistant-task-status",
        ):
            label = panel.findChild(QLabel, name)
            if label is None:
                raise AssertionError(f"missing assistant edit-task {name}")
            texts.append(label.text())
        return (texts[0], texts[1], texts[2])

    def assistant_edit_task_text(self) -> str:
        return "\n".join(self.assistant_edit_task_texts())

    def type_assistant_task_transcript(self, path: str) -> None:
        """Paste one transcript path into the review's real transcript field."""

        from PySide6.QtWidgets import QLineEdit

        field = self._assistant_ai_widget(
            "movix-assistant-task-transcript", QLineEdit
        )
        self._replace_editor_text(
            field, path, description="assistant task transcript"
        )

    def assistant_task_transcript_text(self) -> str:
        from PySide6.QtWidgets import QLineEdit

        field = self._assistant_ai_widget(
            "movix-assistant-task-transcript", QLineEdit
        )
        return field.text()

    def assistant_task_transcript_note(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self._assistant_ai_widget(
            "movix-assistant-task-transcript-note", QLabel
        )
        return label.text()

    def assistant_task_transcript_sources(self) -> list[tuple[str, str]]:
        """The two transcript sources the review offers, as (label, value)."""

        from PySide6.QtWidgets import QComboBox

        combo = self._assistant_ai_widget(
            "movix-assistant-task-transcript-source", QComboBox
        )
        return [
            (combo.itemText(index), combo.itemData(index))
            for index in range(combo.count())
        ]

    def select_assistant_task_transcript_source(self, value: str) -> None:
        """Choose one transcript source through the review's real combo.

        A popup cannot be driven reliably offscreen, so the combo is opened with
        a real click and then moved to the closed value; the resulting change
        signal is the same one a user's selection emits.
        """

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._assistant_ai_widget(
            "movix-assistant-task-transcript-source", QComboBox
        )
        index = combo.findData(value)
        if index < 0:
            raise AssertionError(f"unknown transcript source {value!r}")
        QTest.mouseClick(
            combo,
            Qt.MouseButton.LeftButton,
            pos=combo.rect().center(),
        )
        self.process_events()
        combo.setCurrentIndex(index)
        self.process_events()

    def assistant_task_transcript_model_text(self) -> str:
        """The model row of the on-device transcription source."""

        from PySide6.QtWidgets import QLabel

        label = self._assistant_ai_widget(
            "movix-assistant-task-transcript-model", QLabel
        )
        return label.text()

    def assistant_task_transcript_model_button(self) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self._assistant_ai_widget(
            "movix-assistant-task-transcript-model-download", QPushButton
        )

    def assistant_task_transcript_model_button_state(
        self,
    ) -> tuple[bool, bool, str]:
        """(visible, enabled, label) of the model install action."""

        button = self.assistant_task_transcript_model_button()
        return (button.isVisible(), button.isEnabled(), button.text())

    def click_assistant_task_transcript_model(self) -> None:
        """Install the pinned model because the user pressed the action."""

        self._click_widget(
            self.assistant_task_transcript_model_button(),
            description="assistant task transcript model install",
        )

    def assistant_task_transcript_rows(self) -> tuple[bool, bool]:
        """(SRT path row visible, model row visible)."""

        from PySide6.QtWidgets import QWidget

        path_row = self._assistant_ai_widget(
            "movix-assistant-task-transcript-row", QWidget
        )
        model_row = self._assistant_ai_widget(
            "movix-assistant-task-transcript-model-row", QWidget
        )
        return (path_row.isVisible(), model_row.isVisible())

    def assistant_edit_task_button(self, action: str) -> Any:
        from PySide6.QtWidgets import QPushButton

        object_name = self._EDIT_TASK_BUTTONS[action]
        return self._assistant_ai_widget(object_name, QPushButton)

    def reveal_assistant_edit_task(self, action: str) -> None:
        """Scroll the reading area so one task action is user-reachable."""

        button = self.assistant_edit_task_button(action)
        self._scroll_to_widget(
            button, description=f"assistant edit task {action}"
        )

    def click_assistant_edit_task(self, action: str) -> None:
        self._click_widget(
            self.assistant_edit_task_button(action),
            description=f"assistant edit task {action}",
        )

    def assistant_edit_task_button_state(
        self, action: str
    ) -> tuple[bool, bool]:
        button = self.assistant_edit_task_button(action)
        return (button.isVisible(), button.isEnabled())

    def assistant_task_evidence_text(self) -> str:
        """The bounded evidence follow-up round a user must authorize."""

        from PySide6.QtWidgets import QLabel

        label = self._assistant_ai_widget(
            "movix-assistant-task-evidence-text", QLabel
        )
        return label.text()

    def assistant_task_revision_reasons(self) -> list[tuple[str, str]]:
        from PySide6.QtWidgets import QComboBox

        combo = self._assistant_ai_widget(
            "movix-assistant-task-revision-reason", QComboBox
        )
        return [
            (combo.itemText(index), combo.itemData(index))
            for index in range(combo.count())
        ]

    def select_assistant_task_revision_reason(self, value: str) -> None:
        """Choose one closed revision reason through the real combo."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._assistant_ai_widget(
            "movix-assistant-task-revision-reason", QComboBox
        )
        index = combo.findData(value)
        if index < 0:
            raise AssertionError(f"unknown revision reason {value!r}")
        QTest.mouseClick(
            combo,
            Qt.MouseButton.LeftButton,
            pos=combo.rect().center(),
        )
        self.process_events()
        combo.setCurrentIndex(index)
        self.process_events()

    def type_assistant_task_revision_note(self, text: str) -> None:
        from PySide6.QtWidgets import QLineEdit

        field = self._assistant_ai_widget(
            "movix-assistant-task-revision-note", QLineEdit
        )
        self._replace_editor_text(
            field, text, description="assistant revision note"
        )

    def type_assistant_edit_duration(self, text: str) -> None:
        from PySide6.QtWidgets import QLineEdit

        editor = self._assistant_ai_widget(
            "movix-assistant-task-duration", QLineEdit
        )
        self._replace_editor_text(
            editor, text, description="edit task target length"
        )

    def assistant_edit_duration_text(self) -> str:
        from PySide6.QtWidgets import QLineEdit

        return self._assistant_ai_widget(
            "movix-assistant-task-duration", QLineEdit
        ).text()

    def choose_assistant_edit_audio(self, policy: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._assistant_ai_widget(
            "movix-assistant-task-audio", QComboBox
        )
        target = combo.findData(policy)
        if target < 0:
            raise AssertionError(f"unknown edit audio policy: {policy}")
        self._click_widget(combo, description="edit task audio")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(target):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.wait_for(
            lambda: combo.currentData() == policy,
            description=f"the edit task audio {policy}",
        )

    def assistant_edit_audio(self) -> str:
        from PySide6.QtWidgets import QComboBox

        return self._assistant_ai_widget(
            "movix-assistant-task-audio", QComboBox
        ).currentData()

    def assistant_edit_analysis_checked(self) -> bool:
        from PySide6.QtWidgets import QCheckBox

        return self._assistant_ai_widget(
            "movix-assistant-task-frames", QCheckBox
        ).isChecked()

    def assistant_edit_analysis_enabled(self) -> bool:
        from PySide6.QtWidgets import QCheckBox

        return self._assistant_ai_widget(
            "movix-assistant-task-frames", QCheckBox
        ).isEnabled()

    def click_assistant_edit_analysis(self) -> None:
        """Toggle the edit-task frame authorization on its own indicator.

        The checkbox is stretched across the review row, so its geometric
        centre can fall outside its clickable label area; a user toggles the
        box itself, which is what this semantic action does.
        """

        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QCheckBox

        box = self._assistant_ai_widget(
            "movix-assistant-task-frames", QCheckBox
        )
        self._click_widget(
            box,
            description="edit task frame analysis",
            position=QPoint(8, box.height() // 2),
        )

    def assistant_edit_longform_checked(self) -> bool:
        from PySide6.QtWidgets import QCheckBox

        return self._assistant_ai_widget(
            "movix-assistant-task-longform", QCheckBox
        ).isChecked()

    def click_assistant_edit_longform(self) -> None:
        """Toggle the bounded long-form scan authorization in the review."""

        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QCheckBox

        box = self._assistant_ai_widget(
            "movix-assistant-task-longform", QCheckBox
        )
        self._click_widget(
            box,
            description="edit task long-form scan",
            position=QPoint(8, box.height() // 2),
        )

    def assistant_status_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        return self._assistant_ai_widget(
            "movix-assistant-status", QLabel
        ).text()
    def assistant_transcript(self) -> tuple[tuple[str, str], ...]:
        """Return every projected conversation turn as (text, state)."""

        from PySide6.QtWidgets import QLabel, QWidget

        transcript = self.assistant_panel().findChild(
            QWidget, "movix-assistant-transcript"
        )
        if transcript is None:
            raise AssertionError("missing assistant transcript")
        rows: list[tuple[str, str]] = []
        for bubble in transcript.findChildren(
            QLabel, "movix-assistant-message"
        ):
            state = bubble.parentWidget().findChild(
                QLabel, "movix-assistant-message-state"
            )
            rows.append(
                (
                    bubble.text(),
                    "" if state is None else state.text(),
                )
            )
        return tuple(rows)

    def assistant_transcript_texts(self) -> tuple[str, ...]:
        return tuple(text for text, _state in self.assistant_transcript())

    # -- assistant read-only Asset context ----------------------------------

    def assistant_asset_scope(self) -> str:
        """Return the selected read scope token of the assistant."""

        from PySide6.QtWidgets import QComboBox

        combo = self._assistant_ai_widget(
            "movix-assistant-asset-scope", QComboBox
        )
        return str(combo.currentData())

    def assistant_asset_scope_labels(self) -> tuple[str, ...]:
        """Return the visible scope choices, including their live counts."""

        from PySide6.QtWidgets import QComboBox

        combo = self._assistant_ai_widget(
            "movix-assistant-asset-scope", QComboBox
        )
        return tuple(
            combo.itemText(index) for index in range(combo.count())
        )

    def select_assistant_asset_scope(self, scope: str) -> None:
        """Choose a read scope through the real combo's keyboard path."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._assistant_ai_widget(
            "movix-assistant-asset-scope", QComboBox
        )
        target = combo.findData(scope)
        if target < 0:
            raise AssertionError(f"unknown assistant asset scope: {scope}")
        self._click_widget(combo, description="assistant asset scope")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(target):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.wait_for(
            lambda: combo.currentData() == scope,
            description=f"the assistant asset scope {scope}",
        )

    def assistant_asset_summary_text(self) -> str:
        """Open and read the complete pre-send data disclosure."""

        self.show_assistant_data_permissions()

        from PySide6.QtWidgets import QLabel

        label = self._assistant_ai_widget(
            "movix-assistant-asset-summary", QLabel
        )
        return label.text() if label.isVisible() else ""

    def show_assistant_data_permissions(self) -> None:
        """Expand the data disclosure through its real keyboard focus target."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QToolButton

        toggle = self._assistant_ai_widget(
            "movix-assistant-context-toggle", QToolButton
        )
        if not toggle.isChecked():
            toggle.setFocus()
            QTest.keyClick(toggle, Qt.Key.Key_Space)
            self.wait_for(
                toggle.isChecked, description="the expanded data disclosure"
            )

    def assistant_asset_context_scrollable_area(self) -> Any:
        """Return the bounded scroll area that owns the authorization text."""

        self.show_assistant_data_permissions()

        from PySide6.QtWidgets import QScrollArea

        return self._assistant_ai_widget(
            "movix-assistant-asset-context", QScrollArea
        )

    def assistant_asset_context_scroll_state(self) -> tuple[int, int]:
        """Return ``(value, maximum)`` of the authorization scroll bar."""

        bar = self.assistant_asset_context_scrollable_area().verticalScrollBar()
        return bar.value(), bar.maximum()

    def scroll_assistant_asset_context_to_bottom(self) -> None:
        """Scroll the authorization text to its real user-visible bottom."""

        scroll = self.assistant_asset_context_scrollable_area()
        bar = scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.wait_for(
            lambda: bar.value() == bar.maximum(),
            description="the authorization text bottom",
        )

    def wait_for_assistant_transcript(
        self,
        predicate: Callable[[tuple[tuple[str, str], ...]], bool],
        *,
        description: str,
    ) -> None:
        """Wait for the projected conversation to reach one observable state."""

        self.wait_for(
            lambda: predicate(self.assistant_transcript()),
            description=description,
            observe=self.assistant_transcript,
        )

    def drag_assistant_launcher(self, offset: Any) -> Any:
        """Drag the floating entry by one global offset with real input.

        The press travels less than the Qt drag distance, then one move crosses
        the threshold, and the release ends the gesture. Returns the final
        position of the entry in its parent coordinates.
        """

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        button = self.assistant_launcher()
        start = button.rect().center()
        target = start + offset
        QTest.mousePress(
            button, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            start,
        )
        self.process_events()
        QTest.mouseMove(button, target, 20)
        self.process_events()
        QTest.mouseRelease(
            button, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            target,
        )
        self.process_events()
        return QPoint(button.pos())

    def assistant_launcher_rect(self) -> Any:
        """Return the floating entry rectangle in global screen pixels."""

        from PySide6.QtCore import QPoint, QRect

        button = self.assistant_launcher()
        return QRect(button.mapToGlobal(QPoint(0, 0)), button.size())

    def click_assistant_launcher(self) -> None:
        """Click the entry through the window surface, like a physical mouse.

        The event is dispatched at the entry's real screen position to the
        Workspace window surface, so the platform (not the test) decides which
        surface and widget own that point.
        """

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        point = self.root.mapFromGlobal(self.assistant_launcher_rect().center())
        QTest.mouseClick(
            self.root.windowHandle(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def drag_assistant_launcher_to(self, target: Any) -> Any:
        """Press on the entry and drop it on one global point, like a mouse.

        Every event is dispatched to the Workspace window surface at its real
        screen position, so the release travels over whatever surface the
        pointer passes. Returns the final entry position in parent coordinates.
        """

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        button = self.assistant_launcher()
        surface = self.root.windowHandle()
        start = self.root.mapFromGlobal(self.assistant_launcher_rect().center())
        end = self.root.mapFromGlobal(target)
        QTest.mousePress(
            surface, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            start,
        )
        self.process_events()
        QTest.mouseMove(surface, end, 20)
        self.process_events()
        QTest.mouseRelease(
            surface, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            end,
        )
        self.process_events()
        return QPoint(button.pos())

    def press_assistant_launcher_and_drag(self, target: Any) -> None:
        """Hold a real press on the entry and drag it, without releasing."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        surface = self.root.windowHandle()
        start = self.root.mapFromGlobal(self.assistant_launcher_rect().center())
        end = self.root.mapFromGlobal(target)
        QTest.mousePress(
            surface, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            start,
        )
        self.process_events()
        QTest.mouseMove(surface, end, 20)
        self.process_events()

    def drag_library_card_to_clip(
        self, section: str, tool: str, timeline: Any, clip_id: str | None,
        *, edge: str | None = None, cancel: bool = False,
        new_track_at: Any = None,
        track_index: int | None = None,
        before_release: Any = None,
    ) -> None:
        """Drag a library card to rendered Clip geometry using real input."""
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QListWidget

        self.open_library_section(section)
        grid = self._tabs.currentWidget().findChild(
            QListWidget, "movix-library-cards"
        )
        item = next(grid.item(i) for i in range(grid.count())
                    if grid.item(i).data(Qt.ItemDataRole.UserRole) == tool)
        grid.scrollToItem(item)
        self.process_events()
        source = grid.visualItemRect(item).center()
        view = timeline.root._quick_view
        target = (timeline.new_track_canvas_global_point(new_track_at)
                  if new_track_at is not None else
                  view.mapToGlobal(timeline._card_edge_point(
            clip_id, edge=edge
        ).toPoint()))
        if track_index is not None:
            lane = timeline._timeline_track_lane_center(track_index)
            target.setY(view.mapToGlobal(lane.toPoint()).y())
        local_target = grid.viewport().mapFromGlobal(target)
        QTest.mousePress(grid.viewport(), Qt.MouseButton.LeftButton, pos=source)
        QTest.mouseMove(grid.viewport(), source + QPoint(
            QApplication.startDragDistance() + 1, 0,
        ))
        QTest.mouseMove(grid.viewport(), local_target)
        self.process_events()
        if before_release is not None:
            before_release()
        if cancel:
            QTest.keyClick(grid, Qt.Key.Key_Escape)
        QTest.mouseRelease(
            grid.viewport(), Qt.MouseButton.LeftButton, pos=local_target
        )
        self.process_events()

    def add_library_card(self) -> None:
        """Activate the explicit library add entry with real pointer input."""

        self._click_widget(
            self.library_add_button(), description="library add entry"
        )

    def open_transition_inspection(self) -> None:
        """Reveal the read-only inspector through its real navigation entry."""
        from PySide6.QtWidgets import QComboBox, QToolButton

        page = self._tabs.currentWidget()
        button = page.findChild(QToolButton, "movix-rail-entry-transitions")
        if button is None:
            raise AssertionError("missing transition handles navigation entry")
        self.open_library_tool("transitions", "cross_dissolve")
        editor = page.findChild(QComboBox, "transitionInspectionAlignment")
        self.wait_for(
            lambda: editor is not None and editor.hasFocus(),
            description="transition inspector to become visible and focused",
        )

    def set_transition_duration(self, duration_frames: int) -> None:
        """Change only the frame duration through the real spin box."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSpinBox

        duration = self._tabs.currentWidget().findChild(
            QSpinBox, "transitionInspectionDuration",
        )
        if duration is None:
            raise AssertionError("missing transition duration control")
        self._click_widget(duration, description="transition duration")
        QTest.keyClick(
            duration, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
        )
        QTest.keyClicks(duration, str(duration_frames))
        QTest.keyClick(duration, Qt.Key.Key_Tab)
        self.process_events()

    def set_transition_inspection(
        self, *, alignment_index: int, duration_frames: int,
    ) -> None:
        """Change the session-only estimate through real keyboard intents."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox, QSpinBox

        page = self._tabs.currentWidget()
        alignment = page.findChild(QComboBox, "transitionInspectionAlignment")
        duration = page.findChild(QSpinBox, "transitionInspectionDuration")
        if alignment is None or duration is None:
            raise AssertionError("missing transition inspector controls")
        self._click_widget(alignment, description="transition alignment")
        QTest.keyClick(alignment, Qt.Key.Key_Home)
        for _ in range(alignment_index):
            QTest.keyClick(alignment, Qt.Key.Key_Down)
        QTest.keyClick(alignment, Qt.Key.Key_Return)
        self._click_widget(duration, description="transition duration")
        QTest.keyClick(duration, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(duration, str(duration_frames))
        QTest.keyClick(duration, Qt.Key.Key_Tab)
        self.process_events()

    def set_transition_kind(self, index: int) -> None:
        """Choose the transition kind through the real combo box."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._tabs.currentWidget().findChild(
            QComboBox, "transitionInspectionKind",
        )
        if combo is None:
            raise AssertionError("missing transition kind control")
        self._click_widget(combo, description="transition kind")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def set_transition_color(self, value: str) -> None:
        """Type a pure Fade color through the real line edit."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit

        editor = self._tabs.currentWidget().findChild(
            QLineEdit, "transitionInspectionColor",
        )
        if editor is None:
            raise AssertionError("missing transition color control")
        self._click_widget(editor, description="transition color")
        QTest.keyClick(
            editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
        )
        QTest.keyClicks(editor, value)
        QTest.keyClick(editor, Qt.Key.Key_Tab)
        self.process_events()

    def click_transition_apply(self) -> None:
        """Commit one admitted transition through the real button."""

        from PySide6.QtWidgets import QPushButton

        button = self._tabs.currentWidget().findChild(
            QPushButton, "transitionInspectionApply",
        )
        if button is None:
            raise AssertionError("missing transition apply button")
        self._click_widget(button, description="apply transition")
        self.process_events()

    def click_transition_delete(self) -> None:
        """Delete the selected transition through the real button."""

        from PySide6.QtWidgets import QPushButton

        button = self._tabs.currentWidget().findChild(
            QPushButton, "transitionInspectionDelete",
        )
        if button is None:
            raise AssertionError("missing transition delete button")
        self._click_widget(button, description="delete transition")
        self.process_events()

    def transition_controls(self) -> tuple[int, int, bool, bool, str]:
        """Observe kind index, duration, apply/delete enablement and text."""

        from PySide6.QtWidgets import QPushButton, QSpinBox

        page = self._tabs.currentWidget()
        duration = page.findChild(QSpinBox, "transitionInspectionDuration")
        apply_button = page.findChild(
            QPushButton, "transitionInspectionApply",
        )
        delete_button = page.findChild(
            QPushButton, "transitionInspectionDelete",
        )
        if duration is None or apply_button is None or delete_button is None:
            raise AssertionError("missing transition editor controls")
        return (
            duration.value(),
            duration.maximum(),
            apply_button.isEnabled(),
            delete_button.isEnabled(),
            apply_button.text(),
        )

    def transition_inspection_text(self) -> tuple[str, str, str]:
        """Observe the rendered target, estimate and result text."""
        from PySide6.QtWidgets import QLabel

        page = self._tabs.currentWidget()
        labels = tuple(page.findChild(QLabel, f"transitionInspection{name}")
                       for name in ("Target", "Details", "Status"))
        if any(label is None for label in labels):
            raise AssertionError("missing transition inspection result")
        return tuple(label.text() for label in labels)

    def check_transition_media(self, *, cancel: bool = False) -> None:
        """Start or cancel a source check through the real inspector button."""
        from PySide6.QtWidgets import QPushButton

        name = "CancelCheck" if cancel else "CheckMedia"
        button = self._tabs.currentWidget().findChild(
            QPushButton, f"transitionInspection{name}",
        )
        if button is None:
            raise AssertionError("missing transition media check button")
        self._click_widget(button, description="transition media check")
        self.process_events()

    def transition_media_status(self) -> str:
        """Observe source-check feedback without accessing a private handler."""
        from PySide6.QtWidgets import QLabel

        label = self._tabs.currentWidget().findChild(
            QLabel, "transitionInspectionMediaStatus",
        )
        if label is None:
            raise AssertionError("missing transition media check status")
        return label.text()

    def open_audio_mix(self) -> None:
        """Reveal audio controls through the visible Workspace rail entry."""
        from PySide6.QtWidgets import QComboBox, QToolButton

        page = self._tabs.currentWidget()
        button = page.findChild(QToolButton, "movix-rail-entry-audio")
        if button is None:
            raise AssertionError("missing Audio mix navigation entry")
        self.open_library_tool("audio", "mix")
        editor = page.findChild(QComboBox, "audioMixTrack")
        self.wait_for(
            lambda: editor is not None and editor.hasFocus(),
            description="Audio mix controls to become visible and focused",
        )

    # ------------------------------------------------ audio processing intents
    def set_audio_processing_field(self, name: str, text: str) -> None:
        """Type one exact value into an audio processing/analysis field."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit

        editor = self._tabs.currentWidget().findChild(QLineEdit, name)
        if editor is None:
            raise AssertionError(f"missing audio processing field: {name}")
        if not editor.isEnabled():
            raise AssertionError(f"audio processing field is disabled: {name}")
        self._click_widget(editor, description=name)
        QTest.keyClick(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(editor, text)

    def click_audio_processing(self, name: str) -> None:
        """Click one real audio processing/analysis button by object name."""

        from PySide6.QtWidgets import QAbstractButton

        button = self._tabs.currentWidget().findChild(QAbstractButton, name)
        if button is None:
            raise AssertionError(f"missing audio processing button: {name}")
        if not button.isEnabled():
            raise AssertionError(f"audio processing button is disabled: {name}")
        self._click_widget(button, description=name)

    def set_audio_limiter(
        self,
        *,
        ceiling: str,
        release: str,
        enabled: bool = True,
    ) -> None:
        """Enable and configure the Program limiter through the real controls."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QCheckBox

        page = self._tabs.currentWidget()
        box = page.findChild(QCheckBox, "audioLimiterEnabled")
        if box is None:
            raise AssertionError("missing Program limiter enable control")
        self.set_audio_processing_field("audioLimiterCeiling", ceiling)
        self.set_audio_processing_field("audioLimiterRelease", release)
        if box.isChecked() != enabled:
            box.setFocus()
            QTest.keyClick(box, Qt.Key.Key_Space)
            self.process_events()
        QTest.qWait(0)

    def set_audio_mix_level(self, *, track: bool, text: str) -> None:
        """Edit a persistent audio level using the real spinbox editor."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QDoubleSpinBox

        name = "audioMixTrackLevel" if track else "audioMixElementLevel"
        editor = self._tabs.currentWidget().findChild(QDoubleSpinBox, name)
        if editor is None:
            raise AssertionError(f"missing audio level editor: {name}")
        self._click_widget(editor, description=name)
        QTest.keyClick(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(editor, text)
        QTest.keyClick(editor, Qt.Key.Key_Tab)
        self.process_events()

    def select_audio_mix_channels(self, channels: tuple[int, int] | None) -> None:
        """Select an explicit channel intent through combo keyboard input."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._tabs.currentWidget().findChild(QComboBox, "audioMixChannels")
        index = next((i for i in range(combo.count())
                      if combo.itemData(i) == channels
                      or combo.itemData(i) == list(channels or ())), -1)
        if index < 0:
            raise AssertionError(f"unavailable source channel preset: {channels}")
        self._click_widget(combo, description="source channel selection")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def select_audio_mix_track(self, track_id: str) -> None:
        """Select one Media Track through the real audio-mix combo."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._tabs.currentWidget().findChild(QComboBox, "audioMixTrack")
        index = next(
            (i for i in range(combo.count())
             if combo.itemData(i) == track_id),
            -1,
        )
        if index < 0:
            raise AssertionError(f"audio mix has no track {track_id!r}")
        self._click_widget(combo, description="audio track selection")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def select_audio_mix_element(self, element_id: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._tabs.currentWidget().findChild(QComboBox, "audioMixElement")
        index = next(i for i in range(combo.count())
                     if combo.itemData(i)[1] == element_id)
        self._click_widget(combo, description="audio element selection")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def audio_fade_editor(self, side: str) -> Any:
        """Return the real Clip audio-fade duration editor for one side."""
        from PySide6.QtWidgets import QLineEdit

        name = "audioFadeIn" if side == "in" else "audioFadeOut"
        return self.find_child(
            QLineEdit, name, semantic=f"audio fade {side} field"
        )

    def audio_fade_text(self, side: str) -> str:
        return self.audio_fade_editor(side).text()

    def set_audio_fade(self, side: str, text: str) -> None:
        """Edit one fade duration through the real spin-box editor."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        editor = self.audio_fade_editor(side)
        self._click_widget(editor, description=f"audio fade {side}")
        QTest.keyClick(
            editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
        )
        QTest.keyClicks(editor, text)
        QTest.keyClick(editor, Qt.Key.Key_Tab)
        self.process_events()

    def clear_audio_fade(self) -> None:
        """Turn both fade sides off through the real clear button."""
        from PySide6.QtWidgets import QPushButton

        button = self.find_child(
            QPushButton, "audioFadeClear", semantic="clear audio fade"
        )
        self._click_widget(button, description="clear audio fade")

    def audio_fade_feedback(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(
            QLabel, "audioFadeFeedback", semantic="audio fade feedback"
        )
        return label.text()

    def apply_audio_mix(self) -> None:
        from PySide6.QtWidgets import QPushButton

        button = self._tabs.currentWidget().findChild(QPushButton, "audioMixApply")
        self._click_widget(button, description="apply audio mix")

    # -- Captions ------------------------------------------------------

    def _caption_widget(self, object_type: type[Any], object_name: str) -> Any:
        page = self._tabs.currentWidget()
        if page is None:
            raise AssertionError("the Workspace has no current project page")
        widget = page.findChild(object_type, object_name)
        if widget is None:
            raise AssertionError(f"missing caption control: {object_name}")
        return widget

    def open_captions(self) -> None:
        """Reveal the caption editor through the visible rail entry."""
        from PySide6.QtWidgets import QComboBox, QToolButton

        page = self._tabs.currentWidget()
        button = page.findChild(QToolButton, "movix-rail-entry-captions")
        if button is None:
            raise AssertionError("missing Captions navigation entry")
        self.open_library_tool("captions", "edit")
        editor = page.findChild(QComboBox, "captionTrackSelect")
        self.wait_for(
            lambda: editor is not None and editor.hasFocus(),
            description="caption controls to become visible and focused",
        )

    def _replace_editor_text(
        self,
        editor: Any,
        text: str,
        *,
        description: str,
    ) -> None:
        """Replace one real editor's text through select-all and a real paste.

        Synthesised key clicks cannot carry characters the current keyboard
        layout does not produce, so the text is delivered as a clipboard paste
        and the shared clipboard is cleared again afterwards.
        """

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        self._click_widget(editor, description=description)
        QTest.keyClick(
            editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
        )
        QApplication.clipboard().setText(text)
        try:
            QTest.keyClick(
                editor, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier
            )
            self.process_events()
        finally:
            QApplication.clipboard().clear()
            self.process_events()

    def _type_into(self, object_name: str, text: str, *, kind: str = "line") -> None:
        """Type into one real caption editor through QTest keyboard input.

        Multi-line and non-ASCII text is delivered as a real clipboard paste
        (``Ctrl+V``): synthesised key clicks cannot carry characters that the
        current keyboard layout does not produce, and the glyphs the user types
        must reach the widget unchanged.
        """

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QSpinBox

        if kind == "spin":
            editor = self._caption_widget(QSpinBox, object_name)
        elif kind == "text":
            editor = self._caption_widget(QPlainTextEdit, object_name)
        else:
            editor = self._caption_widget(QLineEdit, object_name)
        if kind == "spin":
            # A spin box consumes typed digits, not a pasted clipboard block.
            self._click_widget(editor, description=object_name)
            QTest.keyClick(
                editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
            )
            QTest.keyClicks(editor, text)
            self.process_events()
        else:
            self._replace_editor_text(
                editor, text, description=object_name
            )
        QTest.keyClick(editor, Qt.Key.Key_Tab)
        self.process_events()

    def set_caption_track_fields(self, *, name: str, language: str) -> None:
        """Fill the caption Track name and language editors."""

        self._type_into("captionTrackName", name)
        self._type_into("captionLanguage", language)

    def click_caption(self, object_name: str) -> None:
        """Click one real caption control by its stable object name."""

        from PySide6.QtWidgets import QPushButton

        button = self._caption_widget(QPushButton, object_name)
        self._click_widget(button, description=object_name)

    def add_caption_track(self, *, name: str, language: str) -> None:
        """Create one Caption Track through the real editors and button."""

        self.set_caption_track_fields(name=name, language=language)
        self.click_caption("captionTrackAdd")
        self.wait_for(
            lambda: any(
                label.startswith(name)
                for label in self.caption_track_labels()
            ),
            description=f"caption track {name!r} to be listed",
            observe=self.caption_track_labels,
        )

    def caption_track_labels(self) -> tuple[str, ...]:
        from PySide6.QtWidgets import QComboBox

        combo = self._caption_widget(QComboBox, "captionTrackSelect")
        return tuple(combo.itemText(index) for index in range(combo.count()))

    def select_caption_track(self, text: str) -> None:
        """Select a Caption Track through the real combo box."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._caption_widget(QComboBox, "captionTrackSelect")
        index = next(
            (
                position
                for position in range(combo.count())
                if combo.itemText(position) == text
            ),
            -1,
        )
        if index < 0:
            raise AssertionError(f"caption track {text!r} is not listed")
        self._click_widget(combo, description="caption track select")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def set_caption_cue(self, *, text: str, start: int, end: int) -> None:
        """Type one cue draft through the real frame and text editors."""

        self._type_into("captionCueStart", str(start), kind="spin")
        self._type_into("captionCueEnd", str(end), kind="spin")
        self._type_into("captionCueText", text, kind="text")

    def add_caption_cue(self, *, text: str, start: int, end: int) -> None:
        self.set_caption_cue(text=text, start=start, end=end)
        self.click_caption("captionCueAdd")
        self.wait_for(
            lambda: self.caption_cue_count() >= 1,
            description="caption cue to be listed",
            observe=self.caption_cue_count,
        )

    def caption_cue_count(self) -> int:
        from PySide6.QtWidgets import QListWidget

        widget = self._caption_widget(QListWidget, "captionCueList")
        return widget.count()

    def caption_cue_labels(self) -> tuple[str, ...]:
        from PySide6.QtWidgets import QListWidget

        widget = self._caption_widget(QListWidget, "captionCueList")
        return tuple(
            widget.item(index).text() for index in range(widget.count())
        )

    def select_caption_cue(self, index: int) -> None:
        from PySide6.QtWidgets import QListWidget

        widget = self._caption_widget(QListWidget, "captionCueList")
        if index < 0 or index >= widget.count():
            raise IndexError(f"caption cue index out of range: {index}")
        widget.setCurrentRow(index)
        self.process_events()

    def selected_caption_cue_label(self) -> str:
        """Return the Inspector list row the caption panel currently shows."""

        from PySide6.QtWidgets import QListWidget

        widget = self._caption_widget(QListWidget, "captionCueList")
        item = widget.currentItem()
        return "" if item is None else item.text()

    def apply_caption_cue(self) -> None:
        self.click_caption("captionCueApply")

    def click_caption_style_apply(self) -> None:
        self.click_caption("captionStyleApply")

    def set_caption_style_value(self, object_name: str, text: str) -> None:
        """Edit one numeric style field through its real spin box."""

        self._type_into(object_name, text, kind="spin")

    def select_caption_style_choice(self, object_name: str, index: int) -> None:
        """Choose one style combo entry through real keyboard input."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._caption_widget(QComboBox, object_name)
        self._click_widget(combo, description=object_name)
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def select_caption_style_choice_text(
        self, object_name: str, text: str
    ) -> None:
        """Choose one style combo entry by its visible text."""

        from PySide6.QtWidgets import QComboBox

        combo = self._caption_widget(QComboBox, object_name)
        index = next(
            (
                position
                for position in range(combo.count())
                if combo.itemText(position) == text
            ),
            -1,
        )
        if index < 0:
            raise AssertionError(f"{text!r} is not a choice of {object_name}")
        self.select_caption_style_choice(object_name, index)

    def caption_feedback(self, object_name: str) -> str:
        from PySide6.QtWidgets import QLabel

        widget = self._caption_widget(QLabel, object_name)
        return widget.text()

    def caption_main_status(self) -> str:
        return self.caption_feedback("captionMainStatus")

    def caption_delivery_status(self) -> tuple[str, str]:
        return (
            self.caption_feedback("captionBurnInStatus"),
            self.caption_feedback("captionSidecarStatus"),
        )

    def caption_font_status(self) -> str:
        return self.caption_feedback("captionFontStatus")

    # -- Titles / Graphics inspector page ------------------------------------

    def open_titles(self) -> None:
        """Reveal the Title/Graphics editor through the real properties page."""

        self.open_inspector_page("text")

    def _graphics_widget(self, object_type: type[Any], object_name: str) -> Any:
        widget = self._tabs.currentWidget().findChild(object_type, object_name)
        if widget is None:
            raise AssertionError(
                f"Titles/Graphics panel has no {object_name!r}"
            )
        return widget

    def click_graphics_control(self, object_name: str) -> None:
        """Activate one real Title/Graphics panel button."""

        from PySide6.QtWidgets import QPushButton

        self._click_widget(
            self._graphics_widget(QPushButton, object_name),
            description=object_name,
        )

    def add_graphics_track(self) -> None:
        self.click_graphics_control("movix-graphics-add-track")

    def add_graphics_title(self) -> None:
        self.click_graphics_control("movix-graphics-add-title")

    def add_graphics_lower_third(self) -> None:
        self.click_graphics_control("movix-graphics-add-lower-third")

    def add_graphics_shape(self) -> None:
        self.click_graphics_control("movix-graphics-add-graphic")

    def graphics_object_count(self) -> int:
        from PySide6.QtWidgets import QListWidget

        return int(self._graphics_widget(
            QListWidget, "movix-graphics-objects"
        ).count())

    def select_graphics_object(self, index: int = 0) -> str:
        """Select one object row with real pointer input."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QListWidget

        widget = self._graphics_widget(QListWidget, "movix-graphics-objects")
        item = widget.item(index)
        if item is None:
            raise AssertionError("no graphics object row to select")
        self._reveal_inspector(widget)
        self._scroll_to_widget(widget, description="graphics objects")
        widget.scrollToItem(item)
        self.process_events()
        QTest.mouseClick(
            widget.viewport(),
            Qt.MouseButton.LeftButton,
            pos=widget.visualItemRect(item).center(),
        )
        self.process_events()
        return str(widget.currentItem().text())

    def select_graphics_object_by_id(self, object_id: str) -> None:
        """Select the object row that carries one stable object identity."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QListWidget

        widget = self._graphics_widget(QListWidget, "movix-graphics-objects")
        index = next(
            (
                row
                for row in range(widget.count())
                if widget.item(row).data(Qt.ItemDataRole.UserRole) == object_id
            ),
            None,
        )
        if index is None:
            raise AssertionError(f"no graphics object row for {object_id!r}")
        self.select_graphics_object(index)
        selected = widget.item(widget.currentRow())
        if selected.data(Qt.ItemDataRole.UserRole) != object_id:
            raise AssertionError(f"graphics object {object_id!r} was not selected")

    def set_graphics_title_text(self, text: str) -> None:
        """Type a title body through the real multi-line editor."""

        from PySide6.QtWidgets import QPlainTextEdit

        self._replace_editor_text(
            self._graphics_widget(
                QPlainTextEdit, "movix-graphics-title-text"
            ),
            text,
            description="title text",
        )

    def set_graphics_primary_text(self, text: str) -> None:
        """Type a lower-third primary line through the real editor."""

        from PySide6.QtWidgets import QLineEdit

        self._replace_editor_text(
            self._graphics_widget(
                QLineEdit, "movix-graphics-primary-text"
            ),
            text,
            description="graphics primary text",
        )

    def set_graphics_background_color(self, text: str) -> None:
        """Type one shape fill colour through the real hex editor."""

        from PySide6.QtWidgets import QLineEdit

        self._replace_editor_text(
            self._graphics_widget(
                QLineEdit, "movix-graphics-background-color"
            ),
            text,
            description="graphics background color",
        )

    def apply_graphics(self) -> None:
        self.click_graphics_control("movix-graphics-apply")

    def click_graphics_tool_button(self, object_name: str) -> None:
        """Activate one real Title/Graphics panel tool button."""

        from PySide6.QtWidgets import QToolButton

        self._click_widget(
            self._graphics_widget(QToolButton, object_name),
            description=object_name,
        )

    def graphics_presets_visible(self) -> bool:
        """True when the style preset cards are offered for the selection."""

        from PySide6.QtWidgets import QGroupBox

        return bool(
            self._graphics_widget(
                QGroupBox, "movix-graphics-presets"
            ).isVisible()
        )

    def graphics_text_animation_visible(self) -> bool:
        from PySide6.QtWidgets import QGroupBox

        return bool(
            self._graphics_widget(
                QGroupBox, "movix-graphics-animation"
            ).isVisible()
        )

    def apply_graphics_style_preset(self, preset_id: str) -> None:
        """Activate one delivered style card by its stable preset id."""

        self.click_graphics_tool_button(
            f"movix-graphics-preset-{preset_id}"
        )

    def _select_graphics_combo(
        self, object_name: str, label: str
    ) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._graphics_widget(QComboBox, object_name)
        target_index = next(
            (
                index
                for index in range(combo.count())
                if combo.itemText(index) == label
            ),
            None,
        )
        if target_index is None:
            raise AssertionError(f"{label!r} is not an available option")
        combo.setFocus()
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(target_index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def _type_graphics_spin(self, object_name: str, value: int) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSpinBox

        spin = self._graphics_widget(QSpinBox, object_name)
        spin.setFocus()
        QTest.keyClick(
            spin, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
        )
        QTest.keyClicks(spin, str(value))
        QTest.keyClick(spin, Qt.Key.Key_Return)
        self.process_events()

    def set_graphics_text_animation(
        self,
        *,
        preset_label: str,
        frames: int,
        easing_label: str = "Linear",
    ) -> None:
        """Choose one reveal preset, its duration and easing like a user."""

        self._select_graphics_combo(
            "movix-graphics-text-animation-preset", preset_label
        )
        self._type_graphics_spin(
            "movix-graphics-text-animation-duration", frames
        )
        self._select_graphics_combo(
            "movix-graphics-text-animation-easing", easing_label
        )

    def apply_graphics_text_animation(self) -> None:
        self.click_graphics_control("movix-graphics-apply-text-animation")

    def clear_graphics_text_animation(self) -> None:
        self._select_graphics_combo(
            "movix-graphics-text-animation-preset", "None"
        )
        self.apply_graphics_text_animation()

    def graphics_feedback(self) -> str:
        from PySide6.QtWidgets import QLabel

        return self._graphics_widget(
            QLabel, "movix-graphics-feedback"
        ).text()

    def graphics_text_animation_max_frames(self) -> int:
        from PySide6.QtWidgets import QSpinBox

        return int(
            self._graphics_widget(
                QSpinBox, "movix-graphics-text-animation-duration"
            ).maximum()
        )

    def select_tab(self, index: int) -> None:
        if index < 0 or index >= self._tabs.count():
            raise IndexError(f"project tab index out of range: {index}")
        rect = self._tab_bar.tabRect(index)
        if not rect.isValid():
            raise AssertionError(
                f"project tab {index} has no clickable geometry"
            )
        self._click_widget(
            self._tab_bar,
            description=f"project tab {index}",
            position=rect.center(),
        )
        self.wait_for(
            lambda: self._tabs.currentIndex() == index,
            description=f"project tab {index} to become current",
            observe=lambda: self._tabs.currentIndex(),
        )

    def close_tab(self, index: int) -> None:
        from PySide6.QtWidgets import QTabBar

        if index < 0 or index >= self._tabs.count():
            raise IndexError(f"project tab index out of range: {index}")
        close_button = self._tab_bar.tabButton(
            index,
            QTabBar.ButtonPosition.RightSide,
        )
        if close_button is None:
            raise AssertionError(f"project tab {index} has no close button")
        previous_count = self._tabs.count()
        self._click_widget(
            close_button,
            description=f"close button for project tab {index}",
        )
        self.wait_for(
            lambda: self._tabs.count() == previous_count - 1,
            description=f"project tab {index} to close",
            observe=lambda: self._tabs.count(),
        )

    def close_tab_with_discard(
        self,
        index: int,
        *,
        recovery: str = "retain",
    ) -> None:
        """Close one dirty tab answering Discard and the recovery question.

        The product raises two real confirmations in sequence: the ordinary
        keep-or-discard question and, right after an explicit Discard, the
        "keep the newest copy for 7 days / delete these copies" question.
        ``recovery`` selects the answer to the second one.
        """

        from PySide6.QtWidgets import QTabBar

        if recovery not in ("retain", "delete"):
            raise ValueError("recovery must be 'retain' or 'delete'")
        if index < 0 or index >= self._tabs.count():
            raise IndexError(f"project tab index out of range: {index}")
        close_button = self._tab_bar.tabButton(
            index,
            QTabBar.ButtonPosition.RightSide,
        )
        if close_button is None:
            raise AssertionError(f"project tab {index} has no close button")
        previous_count = self._tabs.count()

        def closed() -> bool:
            return self._tabs.count() == previous_count - 1

        confirmation = _ChainedDialogAnswer(
            description=f"close-and-discard chain for project tab {index}",
            buttons=(
                "movix-message-dialog-discard",
                f"movix-message-dialog-{recovery}",
            ),
            until=closed,
            owner=self.root.window(),
        )
        confirmation.arm()
        try:
            self._click_widget(
                close_button,
                description=f"close button for project tab {index}",
            )
            self.wait_for(
                closed,
                description=f"project tab {index} to close after Discard",
                observe=lambda: self._tabs.count(),
                timeout_ms=_MODAL_DIALOG_WAIT_MS,
            )
        finally:
            confirmation.stop()
        confirmation.raise_error()

    def timeline(self) -> TimelineDriver:
        from PySide6.QtWidgets import QWidget

        page = self._tabs.currentWidget()
        if page is None:
            raise AssertionError("the Workspace has no current project page")
        adapter = page.findChild(QWidget, "movix-timeline")
        if adapter is None:
            raise AssertionError("current project page has no Timeline adapter")
        return TimelineDriver(
            adapter,
            control_root=page,
            application=self.application,
        )

    def preview(self) -> PreviewDriver:
        from PySide6.QtWidgets import QWidget

        page = self._tabs.currentWidget()
        if page is None:
            raise AssertionError("the Workspace has no current project page")
        panel = page.findChild(QWidget, "movix-program-monitor")
        if panel is None:
            raise AssertionError("current project page has no Preview panel")
        return PreviewDriver(panel, application=self.application)

    def set_program_canvas(
        self,
        *,
        width: int,
        height: int,
        par_numerator: int = 1,
        par_denominator: int = 1,
    ) -> None:
        """Type a new exact canvas into the real Program Settings panel and Apply.

        The intent is the real Apply button; the values are entered through
        QTest key events on the stable editor object names, not by assigning
        control values directly.
        """

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit, QPushButton, QWidget

        page = self._tabs.currentWidget()
        if page is None:
            raise AssertionError("the Workspace has no current project page")
        panel = page.findChild(QWidget, "movix-program-settings-panel")
        if panel is None:
            raise AssertionError("current project page has no Program Settings panel")
        for object_name, value in (
            ("program-settings-width", width),
            ("program-settings-height", height),
            ("program-settings-par-numerator", par_numerator),
            ("program-settings-par-denominator", par_denominator),
        ):
            editor = panel.findChild(QLineEdit, object_name)
            if editor is None:
                raise AssertionError(
                    f"Program Settings panel has no editor {object_name!r}"
                )
            editor.setFocus()
            QTest.keyClick(
                editor,
                Qt.Key.Key_A,
                Qt.KeyboardModifier.ControlModifier,
            )
            QTest.keyClicks(editor, str(value))
            self.process_events()
        apply_button = panel.findChild(QPushButton, "program-settings-apply")
        if apply_button is None:
            raise AssertionError("Program Settings panel has no Apply button")
        self._click_widget(apply_button, description="Program Settings Apply")

    def media_panel(self) -> MediaPanelDriver:
        from PySide6.QtWidgets import QWidget

        page = self._tabs.currentWidget()
        if page is None:
            raise AssertionError("the Workspace has no current project page")
        panel = page.findChild(QWidget, "movix-media-panel")
        if panel is None:
            raise AssertionError("current project page has no Media Panel")
        return MediaPanelDriver(panel, application=self.application)

    def export_task(self) -> ExportDriver:
        """Reveal the Export panel through the window chrome entry."""

        from PySide6.QtWidgets import QToolButton, QWidget

        page = self._tabs.currentWidget()
        if page is None:
            raise AssertionError("the Workspace has no current project page")
        panel = page.findChild(QWidget, "movix-export-panel")
        if panel is None:
            raise AssertionError("current project page has no Export panel")
        button = self.root.findChild(QToolButton, "movix-window-export-button")
        if button is None:
            raise AssertionError("the Workspace has no Export navigation entry")
        self._click_widget(button, description="Export navigation")
        self.wait_for(
            panel.isVisible,
            description="Export panel to become visible",
            observe=panel.isVisible,
        )
        # Root the driver at the tab page, not the panel: every control lookup
        # already resolves through this page and the panel is one of its
        # children.
        return ExportDriver(page, application=self.application)

    def drag_media_asset_to_timeline(
        self,
        asset_id: str,
        global_point: Any,
    ) -> None:
        """Press a Media Panel Asset and drop it on a Timeline lane.

        A real Windows drag crosses the Widgets/Qt Quick boundary: the press
        and the threshold move go to the top-level window that owns the
        implicit mouse grab, then the pointer is over the Timeline's embedded
        Qt Quick native child window and that window receives the crossing move
        and the release. Driving every event at the Media list viewport would
        pass even when that handoff is broken, so this path is the real user
        gesture.
        """

        self.drag_media_asset_over_timeline(asset_id, global_point)
        self.release_media_drag_at(global_point)

    def drag_media_asset_over_timeline(
        self,
        asset_id: str,
        global_point: Any,
    ) -> None:
        """Hold a Media Panel drag with the pointer over the Timeline window."""

        from PySide6.QtCore import QEvent, QPoint, Qt
        from PySide6.QtWidgets import QApplication

        timeline = self.timeline()
        if timeline.root._quick_view is None:
            raise AssertionError("Timeline has no embedded Qt Quick window")
        start = self.media_panel().card_global_center(asset_id)
        threshold = QPoint(
            start.x() + int(QApplication.startDragDistance()) + 8,
            start.y(),
        )
        self._send_window_mouse(
            self.root,
            QEvent.Type.MouseButtonPress,
            start,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
        )
        self.process_events()
        self._send_window_mouse(
            self.root,
            QEvent.Type.MouseMove,
            threshold,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
        )
        self.process_events()
        self._send_quick_mouse(
            timeline.root._quick_view,
            QEvent.Type.MouseMove,
            global_point,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
        )
        self.process_events()

    def move_media_drag_over_timeline(self, global_point: Any) -> None:
        """Send a held-pointer move into the embedded Timeline native window."""

        from PySide6.QtCore import QEvent, Qt

        timeline = self.timeline()
        if timeline.root._quick_view is None:
            raise AssertionError("Timeline has no embedded Qt Quick window")
        self._send_quick_mouse(
            timeline.root._quick_view,
            QEvent.Type.MouseMove,
            global_point,
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
        )
        self.process_events()

    def drag_media_asset_across_timeline(
        self,
        asset_id: str,
        global_points: Any,
        *,
        release_at: Any | None = None,
    ) -> None:
        """Press a Media Asset, hover every Timeline point, then release.

        A real Windows drag keeps the held pointer over the Timeline's embedded
        Qt Quick native window, so each move is a genuine vertical target-track
        change. The production adapter resolves the lane under each point; the
        driver only supplies real held-pointer coordinates and never edits
        Project/session state.
        """

        points = tuple(global_points)
        if not points:
            raise ValueError("global_points must contain at least one point")
        self.drag_media_asset_over_timeline(asset_id, points[0])
        for point in points[1:]:
            self.move_media_drag_over_timeline(point)
        self.release_media_drag_at(
            points[-1] if release_at is None else release_at
        )

    def release_media_drag_at(self, global_point: Any) -> None:
        """Release a Media Panel drag held over the Timeline native window."""

        from PySide6.QtCore import QEvent, Qt

        timeline = self.timeline()
        if timeline.root._quick_view is None:
            raise AssertionError("Timeline has no embedded Qt Quick window")
        self._send_quick_mouse(
            timeline.root._quick_view,
            QEvent.Type.MouseButtonRelease,
            global_point,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
        )
        self.process_events()

    def _send_window_mouse(
        self,
        window: Any,
        kind: Any,
        global_point: Any,
        button: Any,
        buttons: Any,
    ) -> None:
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        origin = window.windowHandle().mapToGlobal(QPoint(0, 0))
        local = QPoint(global_point.x(), global_point.y()) - origin
        event = QMouseEvent(
            kind,
            QPointF(local),
            QPointF(local),
            QPointF(global_point),
            button,
            buttons,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(window.windowHandle(), event)

    def _send_quick_mouse(
        self,
        quick: Any,
        kind: Any,
        global_point: Any,
        button: Any,
        buttons: Any,
    ) -> None:
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        origin = quick.mapToGlobal(QPoint(0, 0))
        local = QPoint(global_point.x(), global_point.y()) - origin
        event = QMouseEvent(
            kind,
            QPointF(local),
            QPointF(local),
            QPointF(global_point),
            button,
            buttons,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(quick, event)

    def source_monitor(self) -> SourceMonitorDriver:
        from PySide6.QtWidgets import QWidget

        page = self._tabs.currentWidget()
        if page is None:
            raise AssertionError("the Workspace has no current project page")
        panel = page.findChild(QWidget, "movix-source-monitor")
        if panel is None:
            raise AssertionError("current project page has no Source Monitor panel")
        return SourceMonitorDriver(panel, application=self.application)

    def switch_monitor_segment(self, segment: str) -> None:
        """Switch monitor segment in narrow mode: 'source' or 'program'."""
        from PySide6.QtWidgets import QToolButton

        page = self._tabs.currentWidget()
        if page is None:
            raise AssertionError("the Workspace has no current project page")
        btn_name = (
            "movix-monitor-segment-source"
            if segment == "source"
            else "movix-monitor-segment-program"
        )
        button = page.findChild(QToolButton, btn_name)
        if button is None:
            raise AssertionError(f"Segment button {btn_name!r} not found")
        self._click_widget(button, description=f"Monitor segment button {segment}")

    def active_monitor_segment(self) -> str:
        page = self._tabs.currentWidget()
        if page is None:
            raise AssertionError("the Workspace has no current project page")
        from PySide6.QtWidgets import QToolButton

        source_btn = page.findChild(QToolButton, "movix-monitor-segment-source")
        program_btn = page.findChild(QToolButton, "movix-monitor-segment-program")
        if source_btn is None or not source_btn.isVisible():
            return "both"
        if source_btn.isChecked():
            return "source"
        if program_btn is not None and program_btn.isChecked():
            return "program"
        return "unknown"

    # -- Project recovery -------------------------------------------------

    def welcome_recovery_entries(self) -> list[str]:
        """Return the visible Welcome recovery rows (title · detail)."""
        from PySide6.QtWidgets import QListWidget

        widget = self.root.findChild(
            QListWidget, "movix-welcome-recovery-list"
        )
        if widget is None:
            raise AssertionError("missing Welcome recovery list")
        if not widget.isVisible():
            return []
        return [widget.item(index).text() for index in range(widget.count())]

    def activate_welcome_recovery_entry(self, index: int = 0) -> None:
        """Activate one Welcome recovery row through a real double click."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QListWidget

        widget = self.root.findChild(
            QListWidget, "movix-welcome-recovery-list"
        )
        if widget is None:
            raise AssertionError("missing Welcome recovery list")
        if widget.count() <= index:
            raise AssertionError(f"missing Welcome recovery row {index}")
        item = widget.item(index)
        widget.scrollToItem(item)
        self.process_events()
        rect = widget.visualItemRect(item)
        QTest.mouseDClick(
            widget.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            rect.center(),
        )
        self.process_events()

    def open_recovery_dialog(self) -> None:
        """Open the Recovery review dialog through the visible Welcome entry."""
        from PySide6.QtWidgets import QPushButton

        button = self.root.findChild(
            QPushButton, "movix-welcome-recovery-manage"
        )
        if button is None:
            raise AssertionError("missing Welcome recovery entry")
        self._click_widget(button, description="Welcome recovery entry")
        self._wait_for_recovery_dialog()

    def open_recovery_dialog_from_menu(self) -> None:
        """Open the Recovery dialog through the Product Menu command."""
        action = getattr(self.root, "_actions", {}).get("recovery")
        if action is None:
            raise AssertionError("missing recovery menu command")
        if not action.isEnabled():
            raise AssertionError("recovery menu command is disabled")
        action.trigger()
        self.process_events()
        self._wait_for_recovery_dialog()

    def _wait_for_recovery_dialog(self) -> None:
        from PySide6.QtWidgets import QDialog

        def dialog() -> Any:
            return self.root.findChild(QDialog, "movix-recovery-dialog")

        self.wait_for(
            lambda: dialog() is not None and dialog().isVisible(),
            description="recovery dialog to become visible",
            observe=dialog,
        )

    def recovery_candidate_rows(self) -> list[tuple[str, str, str, str]]:
        """Return (project, time, state, size) of every dialog candidate row."""
        from PySide6.QtWidgets import QTreeWidget

        tree = self.root.findChild(QTreeWidget, "movix-recovery-candidates")
        if tree is None:
            raise AssertionError("missing recovery candidate list")
        rows: list[tuple[str, str, str, str]] = []
        for index in range(tree.topLevelItemCount()):
            parent = tree.topLevelItem(index)
            for child_index in range(parent.childCount()):
                child = parent.child(child_index)
                rows.append(
                    (
                        child.text(0),
                        child.text(1),
                        child.text(2),
                        child.text(3),
                    )
                )
        return rows

    def recovery_details_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.root.findChild(QLabel, "movix-recovery-details")
        if label is None:
            raise AssertionError("missing recovery details panel")
        return label.text()

    def recovery_status_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.root.findChild(QLabel, "movix-recovery-status")
        if label is None:
            raise AssertionError("missing recovery dialog status")
        return label.text()

    def select_recovery_candidate(self, index: int) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QTreeWidget

        tree = self.root.findChild(QTreeWidget, "movix-recovery-candidates")
        if tree is None:
            raise AssertionError("missing recovery candidate list")
        item = tree.topLevelItem(0)
        position = 0
        for parent_index in range(tree.topLevelItemCount()):
            parent = tree.topLevelItem(parent_index)
            for child_index in range(parent.childCount()):
                if position == index:
                    item = parent.child(child_index)
                position += 1
        if item is None:
            raise AssertionError(f"missing recovery candidate {index}")
        tree.scrollToItem(item)
        self.process_events()
        rect = tree.visualItemRect(item)
        if not rect.isValid():
            tree.expandAll()
            self.process_events()
            rect = tree.visualItemRect(item)
        QTest.mouseClick(
            tree.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            rect.center() if rect.isValid() else QPoint(4, 4),
        )
        self.process_events()

    def click_recovery_action(self, action: str) -> None:
        from PySide6.QtWidgets import QPushButton

        button = self.root.findChild(
            QPushButton, f"movix-recovery-{action}"
        )
        if button is None:
            raise AssertionError(f"missing recovery action {action}")
        self._click_widget(button, description=f"recovery {action}")

    def discard_selected_recovery_candidate(self, *, accept: bool = True) -> None:
        """Confirm or cancel the recovery discard prompt through its buttons."""
        from PySide6.QtWidgets import QApplication, QDialog

        def find() -> Any:
            dialog = QApplication.activeModalWidget()
            if not isinstance(dialog, QDialog):
                return None
            if dialog.objectName() != "movix-message-dialog":
                return None
            return dialog

        def answer(dialog: Any) -> None:
            _click_dialog_button(
                dialog,
                "movix-message-dialog-discard"
                if accept
                else "movix-message-dialog-cancel",
            )

        confirmation = _ModalDialogAnswer(
            description="recovery discard confirmation",
            find=find,
            answer=answer,
            owner=self.root.window(),
        )
        confirmation.arm()
        try:
            self.click_recovery_action("discard")
            self.wait_for(
                lambda: confirmation.finished,
                description="recovery discard confirmation to finish",
                observe=confirmation.observe,
                timeout_ms=_MODAL_DIALOG_WAIT_MS,
            )
        finally:
            confirmation.stop()
        confirmation.raise_error()

    def close_recovery_dialog(self) -> None:
        from PySide6.QtWidgets import QDialog

        def closed() -> bool:
            dialog = self.root.findChild(QDialog, "movix-recovery-dialog")
            # The owner may keep the widget alive until its deferred delete,
            # so "closed" is "no longer shown", not "already destroyed".
            return dialog is None or not dialog.isVisible()

        self.click_recovery_action("close")
        self.wait_for(
            closed,
            description="recovery dialog to close",
            observe=closed,
        )

    def recovery_protection_text(self) -> str:
        """Return the per-tab recovery protection projection in the status bar."""
        from PySide6.QtWidgets import QLabel

        label = self.root.findChild(
            QLabel, "movix-recovery-protection-status"
        )
        if label is None:
            raise AssertionError("missing recovery protection status")
        return label.text()

    def retry_recovery_protection(self) -> None:
        from PySide6.QtWidgets import QToolButton

        button = self.root.findChild(
            QToolButton, "movix-recovery-protection-retry"
        )
        if button is None:
            raise AssertionError("missing recovery retry action")
        if not button.isVisible():
            raise AssertionError("recovery retry action is not visible")
        self._click_widget(button, description="recovery protection retry")

    def recovery_protection_retry_visible(self) -> bool:
        """Whether the per-tab recovery retry action is offered right now."""
        from PySide6.QtWidgets import QToolButton

        button = self.root.findChild(
            QToolButton, "movix-recovery-protection-retry"
        )
        if button is None:
            raise AssertionError("missing recovery retry action")
        return button.isVisible()

    def recovery_group_rows(self) -> list[str]:
        """Return the source label of every dialog group row."""
        from PySide6.QtWidgets import QTreeWidget

        tree = self.root.findChild(QTreeWidget, "movix-recovery-candidates")
        if tree is None:
            raise AssertionError("missing recovery candidate list")
        return [
            tree.topLevelItem(index).text(0)
            for index in range(tree.topLevelItemCount())
        ]


def _rendered_descendant(item: Any, object_name: str) -> Any:
    """Find one rendered item by ``objectName`` in the visual item tree."""

    for child in item.childItems():
        if str(child.objectName()) == object_name:
            return child
        found = _rendered_descendant(child, object_name)
        if found is not None:
            return found
    return None


class TimelineDriver(QtSemanticDriver):
    """Drive Timeline controls through the rendered Qt Quick surface."""

    def __init__(
        self,
        adapter: Any,
        *,
        control_root: Any | None = None,
        application: Any | None = None,
    ) -> None:
        super().__init__(adapter, application=application)
        self._control_root = (
            adapter if control_root is None else control_root
        )
        self._timeline_drag_pointer: Any | None = None

    @property
    def quick_view(self) -> Any:
        quick_view = getattr(self.root, "_quick_view", None)
        if quick_view is None:
            raise AssertionError("Timeline has no active Qt Quick view")
        return quick_view

    @property
    def qml_root(self) -> Any:
        root = self.quick_view.rootObject()
        if root is None:
            raise AssertionError("Timeline Qt Quick view has no root object")
        return root

    def filmstrip_image_states(self) -> tuple[tuple[str, int, bool], ...]:
        """Observe loaded images in the Repeater visual tree."""
        from PySide6.QtQml import QQmlEngine, QQmlExpression

        pending = [self.qml_root]
        states = []
        while pending:
            item = pending.pop()
            pending.extend(item.childItems())
            if item.objectName() == "timelineFilmstripImage":
                # QQuickImageBase::Status has no PySide converter; evaluate
                # its numeric value in the item's existing QML context.
                expression = QQmlExpression(
                    QQmlEngine.contextForObject(item), item, "Number(status)"
                )
                status, _undefined = expression.evaluate()
                states.append((
                    item.property("source").toString(),
                    int(status),
                    item.property("visible"),
                ))
        return tuple(states)

    def _quick_item(self, object_name: str) -> Any:
        from PySide6.QtQuick import QQuickItem

        item = self.qml_root.findChild(QQuickItem, object_name)
        if item is None:
            raise AssertionError(
                f"Timeline has no rendered item {object_name!r}"
            )
        return item

    def _track_headers(self) -> list[Any]:
        from PySide6.QtCore import QObject
        from PySide6.QtQuick import QQuickItem

        repeater = self.qml_root.findChild(QObject, "timelineTrackHeaders")
        if repeater is None:
            raise AssertionError("Timeline has no track header repeater")
        count = repeater.property("count")
        if isinstance(count, bool) or not isinstance(count, int):
            raise AssertionError(
                "Timeline track header count is not an integer"
            )
        headers = []
        for index in range(count):
            header = self._repeater_item(repeater, index)
            if not isinstance(header, QQuickItem):
                raise AssertionError(
                    f"Timeline track header {index} is not a QQuickItem"
                )
            headers.append(header)
        return headers

    def _repeater_item(self, repeater: Any, index: int) -> Any:
        from PySide6.QtCore import (
            Q_ARG,
            QMetaObject,
            Q_RETURN_ARG,
            Qt,
        )
        from PySide6.QtQuick import QQuickItem

        item = QMetaObject.invokeMethod(
            repeater,
            "itemAt",
            Qt.ConnectionType.DirectConnection,
            Q_RETURN_ARG(QQuickItem),
            Q_ARG(int, index),
        )
        return item if isinstance(item, QQuickItem) else None

    def _track_header(self, index: int) -> Any:
        headers = self._track_headers()
        if index < 0 or index >= len(headers):
            raise IndexError(f"rendered track index out of range: {index}")
        return headers[index]

    def _click_quick_item(self, item: Any, *, description: str) -> None:
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtQuick import QQuickItem
        from PySide6.QtTest import QTest

        if not isinstance(item, QQuickItem):
            raise AssertionError(f"{description} is not a QQuickItem")
        if not item.isVisible():
            raise AssertionError(f"{description} is not visible")
        point = item.mapToItem(
            self.qml_root,
            QPointF(item.width() / 2, item.height() / 2),
        )
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(round(point.x()), round(point.y())),
        )
        self.process_events()

    def _open_track_menu(self, index: int) -> None:
        from PySide6.QtQuick import QQuickItem

        header = self._track_header(index)
        buttons = [
            item
            for item in header.findChildren(QQuickItem)
            if item.objectName().startswith("timelineTrackActions-")
        ]
        if len(buttons) != 1:
            raise AssertionError(
                f"track {index} has {len(buttons)} rendered action buttons"
            )
        self._click_quick_item(
            buttons[0],
            description=f"track {index} actions button",
        )
        self.wait_for(
            lambda: self.qml_root.property("trackActionMenuKey") != "",
            description=f"track {index} action menu to open",
            observe=lambda: self.qml_root.property("trackActionMenuKey"),
        )
        menu = self._quick_item("timelineTrackActionsMenu")
        self.wait_for(
            menu.isVisible,
            description=f"track {index} action menu to become visible",
        )

    def _menu_object_names(self, menu: str) -> tuple[str, str]:
        names = {
            "track": (
                "timelineTrackActionsMenu",
                "timelineTrackActionFlickable",
            ),
            "marker": (
                "timelineMarkerActionsMenu",
                "timelineMarkerActionFlickable",
            ),
        }.get(menu)
        if names is None:
            raise ValueError("menu must be 'track' or 'marker'")
        return names

    def menu_is_open(self, menu: str) -> bool:
        """Return whether one QML Timeline action menu is visible."""

        return self._quick_item(self._menu_object_names(menu)[0]).isVisible()

    def menu_content_overflows(self, menu: str) -> bool:
        """Return whether one action menu has more rows than it can show."""

        flickable = self._quick_item(self._menu_object_names(menu)[1])
        return float(flickable.property("contentHeight")) > float(
            flickable.height()
        )

    def menu_content_scroll_offset(self, menu: str) -> float:
        """Return the action menu Flickable's accepted contentY."""

        flickable = self._quick_item(self._menu_object_names(menu)[1])
        return float(flickable.property("contentY") or 0.0)

    def dismiss_action_menus(self) -> None:
        """Click outside open action menus exactly like the user."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        lane = self.lane_window_point(0, self.playhead())
        target = QPoint(
            round(self.quick_view.width() / 2.0),
            round(lane.y()),
        )
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            target,
        )
        self.process_events()
        self.wait_for(
            lambda: self.qml_root.property("trackActionMenuKey") == ""
            and self.qml_root.property("markerActionMenuKey") == "",
            description="open action menus to close",
        )

    def wheel_over_menu(
        self,
        menu: str,
        angle_delta: int,
        *,
        control: bool = False,
        shift: bool = False,
    ) -> None:
        """Send one real wheel event over an open QML action menu."""

        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtTest import QTest

        item = self._quick_item(self._menu_object_names(menu)[0])
        if not item.isVisible():
            raise AssertionError(f"{menu} action menu is not visible")
        point = item.mapToItem(self.qml_root, QPointF(20.0, 20.0))
        modifiers = Qt.KeyboardModifier.NoModifier
        if control:
            modifiers |= Qt.KeyboardModifier.ControlModifier
        if shift:
            modifiers |= Qt.KeyboardModifier.ShiftModifier
        QTest.wheelEvent(
            self.quick_view,
            QPoint(round(point.x()), round(point.y())),
            QPoint(0, angle_delta),
            stateKey=modifiers,
        )
        self.process_events()

    def wheel_over_timeline(
        self,
        angle_delta: int,
        *,
        control: bool = False,
        shift: bool = False,
    ) -> None:
        """Send one real wheel event over the Timeline editing canvas."""

        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtTest import QTest

        lane = self.lane_window_point(0, self.playhead())
        point = QPointF(self.quick_view.width() / 2.0, lane.y())
        modifiers = Qt.KeyboardModifier.NoModifier
        if control:
            modifiers |= Qt.KeyboardModifier.ControlModifier
        if shift:
            modifiers |= Qt.KeyboardModifier.ShiftModifier
        QTest.wheelEvent(
            self.quick_view,
            QPoint(round(point.x()), round(point.y())),
            QPoint(0, angle_delta),
            stateKey=modifiers,
        )
        self.process_events()

    def _click_track_action(self, action_name: str) -> None:
        from PySide6.QtCore import QObject, QPoint, QPointF, Qt
        from PySide6.QtQuick import QQuickItem
        from PySide6.QtTest import QTest

        menu = self._quick_item("timelineTrackActionsMenu")
        repeater = menu.findChild(
            QObject,
            "timelineTrackActionRows",
        )
        if repeater is None:
            raise AssertionError("track action menu has no action repeater")
        count = repeater.property("count")
        target_name = f"timelineTrackAction-{action_name}"
        row = None
        for i in range(count):
            item = self._repeater_item(repeater, i)
            if item is not None and item.objectName() == target_name:
                row = item
                break
        if row is None:
            raise AssertionError(
                f"track action menu has no action row: {action_name}"
            )
        flickable = menu.findChild(QQuickItem, "timelineTrackActionFlickable")
        if flickable is not None:
            row_y = float(row.y())
            row_height = float(row.height())
            flick_height = float(flickable.height())
            content_y = float(flickable.property("contentY") or 0)
            if (
                row_y < content_y
                or (row_y + row_height) > (content_y + flick_height)
            ):
                center = flickable.mapToItem(
                    self.qml_root,
                    QPointF(flickable.width() / 2, flickable.height() / 2),
                )
                cx = round(center.x())
                cy = round(center.y())
                for _ in range(30):
                    cur_content_y = float(flickable.property("contentY") or 0)
                    if (
                        cur_content_y <= row_y
                        and (row_y + row_height)
                        <= (cur_content_y + flick_height)
                    ):
                        break
                    if (row_y + row_height) > (cur_content_y + flick_height):
                        drag_distance = max(15, round(flick_height * 0.35))
                        start_y = cy + drag_distance
                        end_y = cy - drag_distance
                    else:
                        drag_distance = max(15, round(flick_height * 0.35))
                        start_y = cy - drag_distance
                        end_y = cy + drag_distance

                    start_pt = QPoint(cx, start_y)
                    end_pt = QPoint(cx, end_y)
                    QTest.mousePress(
                        self.quick_view,
                        Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier,
                        start_pt,
                    )
                    self.process_events()
                    step = 10 if end_y > start_y else -10
                    for cur_y in range(start_y, end_y, step):
                        QTest.mouseMove(
                            self.quick_view,
                            QPoint(cx, cur_y),
                            delay=20,
                        )
                        self.process_events()
                    QTest.mouseMove(self.quick_view, end_pt, delay=20)
                    self.process_events()
                    QTest.mouseRelease(
                        self.quick_view,
                        Qt.MouseButton.LeftButton,
                        Qt.KeyboardModifier.NoModifier,
                        end_pt,
                    )
                    self.process_events()

            self.wait_for(
                lambda: (
                    not flickable.property("moving")
                    and not flickable.property("dragging")
                ),
                description=f"flickable to finish moving for {action_name}",
            )
            final_content_y = float(flickable.property("contentY") or 0)
            assert (
                final_content_y <= row_y
                and (row_y + row_height) <= (final_content_y + flick_height)
            ), (
                f"target menu row {action_name} is not in visible area: "
                f"content_y={final_content_y}, row_y={row_y}, "
                f"row_h={row_height}, flick_h={flick_height}"
            )
        self._click_quick_item(row, description=f"track action {action_name}")
        self.wait_for(
            lambda: self.qml_root.property("trackActionMenuKey") == "",
            description=f"track action {action_name} menu to close",
            observe=lambda: self.qml_root.property("trackActionMenuKey"),
        )

    def _click_rename_action(self) -> None:
        self._click_track_action("rename")

    def add_video_track(self, index: int = 0) -> None:
        self._open_track_menu(index)
        self._click_track_action("add_video_track")
        self.process_events()

    def move_track_up(self, index: int) -> None:
        """Reorder one lane up through its real Track action menu."""
        self._open_track_menu(index)
        self._click_track_action("move_up")
        self.process_events()

    def move_track_down(self, index: int) -> None:
        """Reorder one lane down through its real Track action menu."""
        self._open_track_menu(index)
        self._click_track_action("move_down")
        self.process_events()

    def add_audio_track(self, index: int = 0) -> None:
        self._open_track_menu(index)
        self._click_track_action("add_audio_track")
        self.process_events()

    def delete_track(self, index: int = 0) -> None:
        self._open_track_menu(index)
        self._click_track_action("delete_track")
        self.process_events()

    def _with_live_track_control(
        self,
        index: int,
        object_prefix: str,
        description: str,
        action: Any,
    ) -> Any:
        from PySide6.QtQuick import QQuickItem

        def _collect_visual_items(item: Any) -> list[Any]:
            result = [item]
            for child in item.childItems():
                result.extend(_collect_visual_items(child))
            return result

        last_error: Exception | None = None
        for _ in range(60):
            try:
                # Hold the delegate list alive: the Repeater wrapper is
                # Python-owned, so dropping it would delete the control.
                headers = self._track_headers()
                if index < 0 or index >= len(headers):
                    raise IndexError(
                        f"rendered track index out of range: {index}"
                    )
                header = headers[index]
                all_buttons = [
                    item
                    for item in _collect_visual_items(header)
                    if item.objectName().startswith(object_prefix)
                ]
                buttons = all_buttons[:1] if all_buttons else []
                if len(buttons) != 1:
                    raise AssertionError(
                        f"track {index} has {len(buttons)} rendered "
                        f"{description} controls (total matching: {len(all_buttons)})"
                    )
                return action(buttons[0])
            except RuntimeError as error:
                # The QML delegate can be rebuilt between envelope updates;
                # re-resolve the live control instead of holding a stale one.
                last_error = error
                self.process_events()
        raise AssertionError(
            f"no live {description} control for track {index}: {last_error}"
        )

    def toggle_track_lock(self, index: int) -> None:
        def click(button: Any) -> None:
            self._click_quick_item(
                button,
                description=f"track {index} lock toggle",
            )

        self._with_live_track_control(
            index,
            "timelineTrackLock-",
            "lock",
            click,
        )
        self.process_events()

    def toggle_track_sync_lock(self, index: int) -> None:
        def click(button: Any) -> None:
            self._click_quick_item(
                button,
                description=f"track {index} sync lock toggle",
            )

        self._with_live_track_control(
            index,
            "timelineTrackSyncLock-",
            "sync lock",
            click,
        )
        self.process_events()

    def track_lock_active(self, index: int) -> bool:
        return bool(
            self._with_live_track_control(
                index,
                "timelineTrackLock-",
                "lock",
                lambda button: button.property("lockActive"),
            )
        )

    def track_sync_lock_active(self, index: int) -> bool:
        return bool(
            self._with_live_track_control(
                index,
                "timelineTrackSyncLock-",
                "sync lock",
                lambda button: button.property("syncLockActive"),
            )
        )

    def set_main_track(
        self,
        index: int = 0,
        *,
        accept: bool = True,
        before_gesture: Callable[[], None] | None = None,
    ) -> None:
        """Confirm the main-Track switch through the real Track menu.

        ``before_gesture`` runs after the answer is armed and before the menu
        action is clicked, which is the only place a test can inject events
        that are unrelated to the dialog (see
        ``tests/ui/test_qt_modal_dialog_answer_regression.py``).
        """

        from PySide6.QtWidgets import QApplication, QDialog

        def find() -> Any:
            dialog = QApplication.activeModalWidget()
            if not isinstance(dialog, QDialog):
                return None
            if dialog.objectName() != "movix-set-main-track-confirmation":
                return None
            return dialog

        def answer(dialog: Any) -> None:
            _click_dialog_button(
                dialog,
                "movix-message-dialog-confirm"
                if accept
                else "movix-message-dialog-cancel",
            )

        confirmation = _ModalDialogAnswer(
            description="Main Track confirmation",
            find=find,
            answer=answer,
            owner=self.root.window(),
        )
        self._open_track_menu(index)
        confirmation.arm()
        if before_gesture is not None:
            before_gesture()
        try:
            self._click_track_action("set_main_track")
            self.wait_for(
                lambda: confirmation.finished,
                description="Main Track confirmation interaction to finish",
                observe=confirmation.observe,
                timeout_ms=_MODAL_DIALOG_WAIT_MS,
            )
        finally:
            confirmation.stop()
        confirmation.raise_error()

    def clear_main_track(self, index: int = 0) -> None:
        self._open_track_menu(index)
        self._click_track_action("clear_main_track")
        self.process_events()

    def main_badge_visible(self, index: int) -> bool:
        return bool(
            self._with_live_track_control(
                index,
                "timelineTrackMainBadge-",
                "main badge",
                lambda badge: badge.isVisible(),
            )
        )

    def main_badge_text(self, index: int) -> str:
        return str(
            self._with_live_track_control(
                index,
                "timelineTrackMainBadge-",
                "main badge",
                lambda badge: badge.property("text"),
            )
        )

    def toggle_magnetic(self, index: int = 0) -> None:
        def click(button: Any) -> None:
            self._click_quick_item(
                button,
                description=f"track {index} magnetic toggle",
            )

        self._with_live_track_control(
            index,
            "timelineTrackMagnetic-",
            "magnetic toggle",
            click,
        )
        self.process_events()

    def magnetic_button_visible(self, index: int) -> bool:
        return bool(
            self._with_live_track_control(
                index,
                "timelineTrackMagnetic-",
                "magnetic toggle",
                lambda button: button.isVisible(),
            )
        )

    def magnetic_button_active(self, index: int) -> bool:
        return bool(
            self._with_live_track_control(
                index,
                "timelineTrackMagnetic-",
                "magnetic toggle",
                lambda button: button.property("magneticActive"),
            )
        )

    def magnetic_enabled(self) -> bool:
        return bool(self.qml_root.property("magneticEnabled"))

    def track_lock_accessible_name(self, index: int) -> str:
        return str(
            self._with_live_track_control(
                index,
                "timelineTrackLock-",
                "lock",
                lambda button: button.property("accessibleName"),
            )
        )

    def track_sync_lock_accessible_name(self, index: int) -> str:
        return str(
            self._with_live_track_control(
                index,
                "timelineTrackSyncLock-",
                "sync lock",
                lambda button: button.property("accessibleName"),
            )
        )







    def track_lock_tooltip(self, index: int) -> str:
        return str(
            self._with_live_track_control(
                index,
                "timelineTrackLock-",
                "lock",
                lambda button: button.property("tooltipText"),
            )
        )

    def track_sync_lock_tooltip(self, index: int) -> str:
        return str(
            self._with_live_track_control(
                index,
                "timelineTrackSyncLock-",
                "sync lock",
                lambda button: button.property("tooltipText"),
            )
        )




    def _track_model_data(self, index: int) -> dict[str, Any]:
        header = self._track_header(index)
        model_data = header.property("modelData")
        if not isinstance(model_data, dict):
            raise AssertionError(
                f"track {index} has no dict modelData: {model_data!r}"
            )
        return model_data

    def toggle_track_mute(self, index: int) -> None:
        self._open_track_menu(index)
        self._click_track_action("toggle_mute")
        self.process_events()

    def toggle_track_solo(self, index: int) -> None:
        self._open_track_menu(index)
        self._click_track_action("toggle_solo")
        self.process_events()

    def track_mute_active(self, index: int) -> bool:
        return bool(self._track_model_data(index).get("muted"))

    def track_solo_active(self, index: int) -> bool:
        return bool(self._track_model_data(index).get("soloed"))

    def track_audio_solo_filtered(self, index: int) -> bool:
        return bool(self._track_model_data(index).get("audioSoloFiltered"))

    def track_mute_indicator_visible(self, index: int) -> bool:
        from PySide6.QtQuick import QQuickItem

        header = self._track_header(index)
        prefix = "timelineTrackMuteIndicator-"
        items = [
            item
            for item in header.findChildren(QQuickItem)
            if item.objectName().startswith(prefix)
        ]
        return bool(items) and items[0].isVisible()

    def track_solo_indicator_visible(self, index: int) -> bool:
        from PySide6.QtQuick import QQuickItem

        header = self._track_header(index)
        prefix = "timelineTrackSoloIndicator-"
        items = [
            item
            for item in header.findChildren(QQuickItem)
            if item.objectName().startswith(prefix)
        ]
        return bool(items) and items[0].isVisible()

    def track_action_names(self, index: int) -> tuple[str, ...]:
        """Open the real Track action menu and list its action identifiers."""

        self._open_track_menu(index)
        raw_rows = self.qml_root.property("trackActionRows") or []
        rows = raw_rows.toVariant() if hasattr(raw_rows, "toVariant") else raw_rows
        names = tuple(
            str(row.get("action"))
            for row in rows
            if isinstance(row, dict)
        )
        self.dismiss_action_menus()
        return names

    def track_header_indicator_geometry(
        self, index: int
    ) -> dict[str, tuple[float, float, float, float, bool]]:
        """Return rendered rects for the label and audio state indicators."""
        from PySide6.QtQuick import QQuickItem

        header = self._track_header(index)
        prefixes = (
            ("timelineTrackHeaderLabel-", "label"),
            ("timelineTrackMuteIndicator-", "mute"),
            ("timelineTrackSoloIndicator-", "solo"),
            ("timelineTrackSoloFilteredIndicator-", "filtered"),
            ("timelineTrackActions-", "menu"),
        )
        geometry: dict[str, tuple[float, float, float, float, bool]] = {}
        for prefix, key in prefixes:
            for item in header.findChildren(QQuickItem):
                if item.objectName().startswith(prefix):
                    geometry[key] = (
                        float(item.x()),
                        float(item.y()),
                        float(item.width()),
                        float(item.height()),
                        bool(item.isVisible()),
                    )
                    break
        return geometry








    def toggle_clip_mute(self) -> None:
        self.open_product_edit_menu()
        self.click_edit_menu_action("mute_audio")
        self.process_events()

    def card_muted(self, clip_id: str) -> bool:
        from PySide6.QtCore import QObject

        visual_key = self.card_key_for_clip(clip_id)
        repeater = self.qml_root.findChild(QObject, "timelineCards")
        if repeater is None:
            raise AssertionError("Timeline has no rendered card repeater")
        count = repeater.property("count")
        for index in range(count):
            item = self._repeater_item(repeater, index)
            if item is None:
                continue
            if str(item.objectName()) != f"timelineCard-{visual_key}":
                continue
            visual = item.property("visual")
            if isinstance(visual, dict):
                return bool(visual.get("muted"))
            raise AssertionError(
                f"Timeline card {visual_key!r} has no visual record"
            )
        raise AssertionError(
            f"Timeline has no rendered card {visual_key!r}"
        )

    def track_count(self) -> int:
        return len(self._track_headers())

    def track_labels(self) -> list[str]:
        from PySide6.QtQuick import QQuickItem

        labels: list[str] = []
        for header in self._track_headers():
            text_items = [
                item
                for item in header.findChildren(QQuickItem)
                if item.objectName().startswith("timelineTrackHeaderLabel-")
            ]
            if text_items:
                labels.append(str(text_items[0].property("text")))
            else:
                labels.append("")
        return labels

    def rename_track(
        self,
        index: int,
        value: str | None,
        *,
        accept: bool = True,
        before_gesture: Callable[[], None] | None = None,
    ) -> None:
        """Rename a Track through its real text prompt.

        ``before_gesture`` runs after the answer is armed and before the menu
        action is clicked (see ``set_main_track``).
        """

        self._open_track_menu(index)

        rename = _InputDialogAnswer(
            description="Rename Track dialog",
            value=value,
            accept=accept,
            owner=self.root.window(),
        )
        rename.arm()
        if before_gesture is not None:
            before_gesture()
        try:
            self._click_rename_action()
            self.wait_for(
                lambda: rename.finished,
                description="Rename Track dialog interaction to finish",
                observe=rename.observe,
                timeout_ms=_MODAL_DIALOG_WAIT_MS,
            )
        finally:
            rename.stop()
        rename.raise_error()

    def timeline_tool(self, object_name: str) -> Any:
        """Return one real Timeline tool-area button by stable object name."""

        from PySide6.QtWidgets import QToolButton

        button = self._control_root.findChild(QToolButton, object_name)
        if button is None:
            raise AssertionError(f"Timeline has no {object_name}")
        return button

    def click_timeline_tool(self, object_name: str) -> None:
        """Activate one Timeline tool-area button with real pointer input."""

        self._click_widget(
            self.timeline_tool(object_name),
            description=f"Timeline tool {object_name}",
        )

    def click_split_tool(self) -> None:
        """Split at the playhead through the direct Timeline edit entry."""

        self.click_timeline_tool("timeline-split-button")

    def click_delete_tool(self) -> None:
        """Delete the selection through the direct Timeline edit entry."""

        self.click_timeline_tool("timeline-delete-button")

    def click_zoom_in(self) -> None:
        """Zoom in through the real Timeline toolbar button."""

        from PySide6.QtWidgets import QToolButton

        button = self._control_root.findChild(
            QToolButton,
            "timeline-zoom-in-button",
        )
        if button is None:
            raise AssertionError("Timeline has no Zoom In button")
        self._click_widget(button, description="Timeline Zoom In button")

    def click_zoom_out(self) -> None:
        """Zoom out through the real Timeline toolbar button."""

        from PySide6.QtWidgets import QToolButton

        button = self._control_root.findChild(
            QToolButton,
            "timeline-zoom-out-button",
        )
        if button is None:
            raise AssertionError("Timeline has no Zoom Out button")
        self._click_widget(button, description="Timeline Zoom Out button")

    def zoom_in_until_scale_at_least(
        self,
        minimum: float,
        *,
        max_steps: int = 48,
    ) -> None:
        """Click the real Zoom In tool until the density reaches a floor.

        The default per-tab viewport shows about 120 seconds, so one frame maps
        to far less than one logical pixel. A test that drives an exact-frame
        pointer delta must first establish an expressible density through the
        real toolbar control instead of assuming the retired 1x default.
        """

        if minimum <= 0:
            raise ValueError("minimum must be positive")
        from PySide6.QtWidgets import QToolButton

        button = self._control_root.findChild(
            QToolButton,
            "timeline-zoom-in-button",
        )
        if button is None:
            raise AssertionError("Timeline has no Zoom In button")
        for _ in range(max_steps):
            if float(self.viewport_scale()) >= minimum:
                return
            # A freshly opened tab can expose the toolbar before its first
            # accepted layout enables the zoom control.
            self.wait_for(
                button.isEnabled,
                description="Timeline Zoom In button to become enabled",
            )
            self.click_zoom_in()
        raise AssertionError(
            f"Timeline zoom did not reach density {minimum!r}"
        )

    def window_pixels_for_seconds(self, seconds: object) -> float:
        """Return the accepted window-pixel length of one time span.

        ``seconds`` is a time span, not a timestamp. A test uses it to convert
        the exact time delta it intends into the pointer delta the accepted
        density can express; the assertions still read the resulting owner
        state, so the gesture itself stays under test.
        """

        from fractions import Fraction

        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        if envelope is None or projection is None:
            raise AssertionError("Timeline has no active render envelope")
        if hasattr(seconds, "to_fraction"):
            value = Fraction(seconds.to_fraction())
        else:
            value = Fraction(seconds)
        return float(
            value
            * projection._pixels_per_second
            * envelope.viewport_visual.scale_x
        )

    def horizontal_scrollbar_active(self) -> bool:
        """Return whether the real Timeline horizontal bar can be driven."""

        bar = self.root._horizontal_scrollbar
        return bool(bar.isVisible() and bar.isEnabled())

    def vertical_scrollbar_active(self) -> bool:
        """Return whether the real Timeline vertical bar can be driven."""

        bar = self.root._vertical_scrollbar
        return bool(bar.isVisible() and bar.isEnabled())

    def vertical_scroll_offset(self) -> float:
        """Return the current vertical viewport scroll offset."""

        envelope = self.root._accepted_render_envelope
        if envelope is None:
            return 0.0
        return float(envelope.viewport.offset_y)

    def use_horizontal_scale_1x(self) -> None:
        """Normalize the horizontal density to 1x through the viewport owner.

        The default ~5 minute editing viewport makes short Clips only a few
        device pixels wide, so a semantic body press would resolve to an edge
        trim. Tests that need a body drag normalize the density first; the
        session viewport stays user-owned and no Project state changes.
        """

        from fractions import Fraction

        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None or envelope.viewport.horizontal_scale == Fraction(1, 1):
            return
        adapter._propose_horizontal_scale(Fraction(1, 1))
        self.wait_for(
            lambda: (
                adapter._input_envelope() is not None
                and adapter._input_envelope().viewport.horizontal_scale
                == Fraction(1, 1)
            ),
            description="1x horizontal scale",
            timeout_ms=5_000,
        )
        self.process_events()

    def scroll_horizontal_steps(self, steps: int) -> None:
        """Scroll the visible horizontal bar by real single-step key presses."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        bar = self.root._horizontal_scrollbar
        if not bar.isVisible() or not bar.isEnabled():
            raise AssertionError("Timeline horizontal scrollbar is not active")
        bar.setFocus(Qt.FocusReason.OtherFocusReason)
        key = Qt.Key.Key_Right if steps > 0 else Qt.Key.Key_Left
        for _ in range(abs(steps)):
            QTest.keyClick(bar, key)
            self.process_events()

    def scroll_horizontal_page(self, steps: int) -> None:
        """Scroll the Timeline by real page clicks on the horizontal scrollbar.

        ``steps > 0`` clicks the forward page trough; ``steps < 0`` clicks the
        backward trough. The click is a genuine mouse gesture on the existing
        Qt scrollbar, so the adapter's own value/action path resolves the new
        offset exactly like a user drag of the trough.
        """

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QStyle, QStyleOptionSlider

        bar = self.root._horizontal_scrollbar
        if not bar.isVisible() or not bar.isEnabled():
            raise AssertionError("Timeline horizontal scrollbar is not active")
        option = QStyleOptionSlider()
        bar.initStyleOption(option)
        if steps > 0:
            subcontrol = QStyle.SubControl.SC_ScrollBarAddPage
        elif steps < 0:
            subcontrol = QStyle.SubControl.SC_ScrollBarSubPage
        else:
            return
        rect = bar.style().subControlRect(
            QStyle.ComplexControl.CC_ScrollBar,
            option,
            subcontrol,
            bar,
        )
        if not rect.isValid() or rect.width() <= 0 or rect.height() <= 0:
            raise AssertionError("Timeline scrollbar page sub-control is hidden")
        for _ in range(abs(steps)):
            QTest.mousePress(
                bar,
                Qt.MouseButton.LeftButton,
                pos=rect.center(),
            )
            QTest.mouseRelease(
                bar,
                Qt.MouseButton.LeftButton,
                pos=rect.center(),
            )
            self.process_events()

    def drag_horizontal_scrollbar(
        self,
        dx: float,
        *,
        steps: int = 4,
        observe: object | None = None,
    ) -> None:
        """Press the horizontal slider handle, move it, then release.

        ``observe`` is invoked after every intermediate move **while the
        button is still held**, so a caller can assert operation-period state
        during a continuous scrollbar drag instead of only after it settles.
        """

        self._drag_scrollbar_slider(
            self.root._horizontal_scrollbar,
            axis="horizontal",
            dx=dx,
            dy=0.0,
            steps=steps,
            observe=observe,
        )

    def drag_vertical_scrollbar(
        self,
        dy: float,
        *,
        steps: int = 4,
        observe: object | None = None,
    ) -> None:
        """Press the vertical slider handle, move it, then release."""

        self._drag_scrollbar_slider(
            self.root._vertical_scrollbar,
            axis="vertical",
            dx=0.0,
            dy=dy,
            steps=steps,
            observe=observe,
        )

    def _drag_scrollbar_slider(
        self,
        bar: object,
        *,
        axis: str,
        dx: float,
        dy: float,
        steps: int,
        observe: object | None,
    ) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QStyle, QStyleOptionSlider

        if not isinstance(steps, int) or steps <= 0:
            raise ValueError("steps must be a positive integer")
        if not bar.isVisible() or not bar.isEnabled():
            raise AssertionError(
                f"Timeline {axis} scrollbar is not active"
            )
        option = QStyleOptionSlider()
        bar.initStyleOption(option)
        handle = bar.style().subControlRect(
            QStyle.ComplexControl.CC_ScrollBar,
            option,
            QStyle.SubControl.SC_ScrollBarSlider,
            bar,
        )
        if handle.width() <= 0 or handle.height() <= 0:
            raise AssertionError("Timeline scrollbar handle is not visible")
        start = handle.center()
        QTest.mousePress(
            bar,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            start,
        )
        self.process_events()
        for step in range(1, steps + 1):
            point = QPoint(
                start.x() + round(dx * step / steps),
                start.y() + round(dy * step / steps),
            )
            QTest.mouseMove(bar, point)
            self.process_events()
            if observe is not None:
                observe()
        QTest.mouseRelease(
            bar,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(start.x() + round(dx), start.y() + round(dy)),
        )
        self.process_events()

    def click_undo(self) -> None:
        from PySide6.QtWidgets import QToolButton

        button = self._control_root.findChild(
            QToolButton,
            "timeline-undo-button",
        )
        if button is None:
            raise AssertionError("Timeline has no Undo button")
        self._click_widget(button, description="Timeline Undo button")

    def click_redo(self) -> None:
        from PySide6.QtWidgets import QToolButton

        button = self._control_root.findChild(
            QToolButton,
            "timeline-redo-button",
        )
        if button is None:
            raise AssertionError("Timeline has no Redo button")
        self._click_widget(button, description="Timeline Redo button")

    def _card_edge_point(self, clip_id: str, *, edge: str | None = None) -> Any:
        from PySide6.QtCore import QPointF

        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        projection = adapter._render_owner.projection
        if projection is None:
            raise AssertionError("Timeline has no active projection")
        visual_key = projection._resolve_visual_key(clip_id)
        card = next(
            (c for c in envelope.snapshot.cards if c.visual_key == visual_key),
            None,
        )
        if card is None:
            raise AssertionError(f"Timeline has no card for clip {clip_id!r}")
        left, top, width, height = adapter._card_window_geometry(card, envelope)
        # One logical pixel inside an edge is body-adjacent on a card only a few
        # pixels wide, so a precise edge press insets by at most a tenth of the
        # card. Wide cards keep the historical one-pixel inset, which stays
        # inside the fixed 14 logical-px edge lane.
        inset = min(1.0, float(width) * 0.1)
        if edge == "start":
            x = left + inset
        elif edge == "end":
            x = left + width - inset
        else:
            x = left + width / 2
        # Clip overlays occupy their own hit regions above the backing card.
        # Use the exposed bottom of its edge for a Clip trim, not an overlay.
        y = top + height / 2 if edge is None else top + height - 4
        return QPointF(float(x), float(y))

    def click_clip(self, clip_id: str) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        point = self._card_edge_point(clip_id)
        playhead_x = self.ruler_window_point(self.playhead()).x()
        if abs(point.x() - playhead_x) <= 5:
            candidates = (
                self.card_body_point(clip_id, fraction=0.25),
                self.card_body_point(clip_id, fraction=0.75),
            )
            point = max(candidates, key=lambda p: abs(p.x() - playhead_x))
        qpoint = QPoint(round(point.x()), round(point.y()))
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            qpoint,
        )
        self.process_events()

    def select_clip(self, clip_id: str) -> None:
        self.click_clip(clip_id)

    def box_select_clips(
        self, start_time: Any, end_time: Any, *,
        start_track: int = 0, end_track: int = 0,
        additive: bool = False, cancel: bool = False,
    ) -> None:
        """Drag from blank lane space using projected lane/time geometry."""
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        start = self.lane_window_point(start_track, start_time).toPoint()
        end = self.lane_window_point(end_track, end_time).toPoint()
        end += QPoint(0, 12)
        modifiers = (
            Qt.KeyboardModifier.ControlModifier if additive
            else Qt.KeyboardModifier.NoModifier
        )
        QTest.mousePress(
            self.quick_view, Qt.MouseButton.LeftButton, modifiers, start,
        )
        assert self.root._marquee_origin is not None, (
            start, self.root._accepted_render_envelope.snapshot.cards,
        )
        QTest.mouseMove(self.quick_view, end)
        self.process_events()
        if cancel:
            QTest.keyClick(self.quick_view, Qt.Key.Key_Escape)
        QTest.mouseRelease(
            self.quick_view, Qt.MouseButton.LeftButton, modifiers, end,
        )
        self.process_events()

    def toggle_clip_selection(self, clip_id: str) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        point = self._card_edge_point(clip_id)
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.ControlModifier,
            QPoint(round(point.x()), round(point.y())),
        )
        self.process_events()

    def request_clip_detach_menu(self, clip_id: str) -> None:
        """Right-click one Clip card to open the real per-Element Detach menu."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        point = self._card_edge_point(clip_id)
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(round(point.x()), round(point.y())),
        )
        self.process_events()

    def clip_detach_menu(self) -> Any:
        from PySide6.QtWidgets import QMenu

        menu = self._control_root.findChild(
            QMenu,
            "timelineClipContextMenu",
        )
        if menu is None:
            raise AssertionError("Timeline has no clip context menu")
        return menu

    def clip_context_action_names(self) -> tuple[str, ...]:
        """Every non-separator entry of the one Clip context menu."""

        return tuple(
            action.objectName()
            for action in self.clip_detach_menu().actions()
            if not action.isSeparator()
        )

    def clip_detach_action_names(self) -> tuple[str, ...]:
        """The Detach entries of the one Clip context menu."""

        return tuple(
            action.objectName()
            for action in self.clip_detach_menu().actions()
            if not action.isSeparator()
            and action.objectName().startswith("timelineDetach")
        )

    def click_clip_detach_action(self, object_name: str) -> None:
        """Trigger one Detach item with a real mouse click on the open menu."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        menu = self.clip_detach_menu()
        action = next(
            (
                item
                for item in menu.actions()
                if item.objectName() == object_name
            ),
            None,
        )
        if action is None:
            raise AssertionError(f"Detach menu has no action {object_name!r}")
        center = menu.actionGeometry(action).center()
        QTest.mouseClick(
            menu,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(center.x(), center.y()),
        )
        self.process_events()

    def blade_button(self) -> Any:
        from PySide6.QtWidgets import QToolButton

        button = self._control_root.findChild(
            QToolButton,
            "timeline-blade-button",
        )
        if button is None:
            raise AssertionError("Timeline has no Blade tool button")
        return button

    def toggle_blade(self) -> None:
        """Toggle the session-only razor tool with a real pointer click."""

        self._click_widget(
            self.blade_button(),
            description="Timeline Blade tool button",
        )
        self.process_events()

    def blade_enabled(self) -> bool:
        return bool(self.root.blade_enabled)

    def blade_razor_visual(self) -> dict[str, Any]:
        return dict(self.qml_root.property("bladeVisual") or {})

    def _card_window_box(
        self,
        clip_id: str,
    ) -> tuple[float, float, float, float, Any]:
        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        projection = adapter._render_owner.projection
        if projection is None:
            raise AssertionError("Timeline has no active projection")
        visual_key = projection._resolve_visual_key(clip_id)
        card = next(
            (c for c in envelope.snapshot.cards if c.visual_key == visual_key),
            None,
        )
        if card is None:
            raise AssertionError(f"Timeline has no card for clip {clip_id!r}")
        left, top, width, height = adapter._card_window_geometry(card, envelope)
        return (
            float(left),
            float(top),
            float(width),
            float(height),
            card,
        )

    def card_body_point(
        self,
        clip_id: str,
        fraction: float = 0.5,
        *,
        dy: float = 0.0,
    ) -> Any:
        """Return a window point inside the card at ``fraction`` of its width."""

        from PySide6.QtCore import QPoint

        if not 0.0 <= fraction <= 1.0:
            raise ValueError("fraction must be between 0.0 and 1.0")
        left, top, width, height, _card = self._card_window_box(clip_id)
        return QPoint(
            round(left + width * fraction),
            round(top + height / 2 + dy),
        )

    def card_body_content_x(self, clip_id: str, fraction: float = 0.5) -> Any:
        """Return the exact content x for one card-body fraction."""

        _left, _top, _width, _height, card = self._card_window_box(clip_id)
        return card.geometry.x + card.geometry.width * fraction

    def card_content_bounds(self, clip_id: str) -> tuple[Any, Any]:
        """Return the exact (start, end) content x of one rendered card."""

        _left, _top, _width, _height, card = self._card_window_box(clip_id)
        return card.geometry.x, card.geometry.x + card.geometry.width

    def click_clip_content_x(self, clip_id: str, content_x: Any) -> Any:
        """Click one card at an exact content x; return the window point."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        left, top, _width, height, card = self._card_window_box(clip_id)
        fraction = (content_x - card.geometry.x) / card.geometry.width
        point = QPoint(
            round(left + float(card.geometry.width) * float(fraction)),
            round(top + height / 2),
        )
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()
        return point

    def pixels_per_second(self) -> int:
        projection = self.root._render_owner.projection
        if projection is None:
            raise AssertionError("Timeline has no active projection")
        return int(projection._pixels_per_second)

    def time_for_window_x(self, window_x: float) -> Any:
        """Resolve one window x to the nearest edit frame via the projection."""

        from fractions import Fraction

        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        if envelope is None or projection is None:
            raise AssertionError("Timeline has no active render projection")
        exact = Fraction(str(window_x)).limit_denominator(1_000_000)
        content_x = adapter._marker_content_x_for_window_x(exact, envelope)
        return projection._time_for_content_x(content_x)

    def rendered_tracks(self) -> Any:
        """Return the immutable rendered track projections."""

        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        return envelope.snapshot.tracks

    def track_kind(self, index: int) -> str:
        return str(self.rendered_tracks()[index].track_kind)

    def lane_window_point(self, index: int, time: Any) -> Any:
        """Return the exact quick-window point for one lane and exact time."""

        from fractions import Fraction

        from PySide6.QtCore import QPointF

        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        if envelope is None or projection is None:
            raise AssertionError("Timeline has no active render envelope")
        track = envelope.snapshot.tracks[index]
        visual = envelope.viewport_visual
        window_x = (
            128
            + visual.framing_inset_x
            + Fraction(time.to_fraction()) * projection._pixels_per_second * visual.scale_x
            - visual.pixel_scroll_x
        )
        window_y = (
            track.geometry.y
            - visual.pixel_scroll_y
            + track.geometry.height / 2
        )
        return QPointF(float(window_x), float(window_y))

    def global_point_for_window_point(self, point: Any) -> Any:
        """Map one quick-window point to a global screen point."""

        adapter = self.root
        container = adapter._container
        if container is None:
            raise AssertionError("Timeline has no active render container")
        widgets_point = adapter._quick_window_to_widgets(point)
        return container.mapToGlobal(widgets_point.toPoint())

    def lane_global_point(self, index: int, time: Any) -> Any:
        return self.global_point_for_window_point(
            self.lane_window_point(index, time)
        )

    def canvas_window_point(self, time: Any, *, lane_offset: float = 16.0) -> Any:
        """Quick-window point on the empty-Timeline canvas below the ruler.

        ``TE-REQ-052A`` empty-Timeline drop: with no rendered Track there is no
        lane, so this addresses the real editing canvas just under the time
        ruler using the same projection mapping the adapter uses.
        """

        from fractions import Fraction

        from PySide6.QtCore import QPointF

        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        if envelope is None or projection is None:
            raise AssertionError("Timeline has no active render envelope")
        visual = envelope.viewport_visual
        window_x = (
            128
            + visual.framing_inset_x
            + Fraction(time.to_fraction())
            * projection._pixels_per_second
            * visual.scale_x
            - visual.pixel_scroll_x
        )
        window_y = (
            envelope.snapshot.ruler.geometry.height + lane_offset
        )
        return QPointF(float(window_x), float(window_y))

    def canvas_global_point(self, time: Any, *, lane_offset: float = 16.0) -> Any:
        return self.global_point_for_window_point(
            self.canvas_window_point(time, lane_offset=lane_offset)
        )

    def new_track_canvas_window_point(
        self,
        time: Any,
        *,
        offset: float = 16.0,
    ) -> Any:
        """Quick-window point on the new-Track canvas below every real lane.

        ``TE-REQ-115``: the region is the visible editing canvas below the last
        rendered lane, right of the gutter and below the ruler. This addresses
        it with the same projection mapping the adapter uses.
        """

        from fractions import Fraction

        from PySide6.QtCore import QPointF

        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        if envelope is None or projection is None:
            raise AssertionError("Timeline has no active render envelope")
        tracks = envelope.snapshot.tracks
        if not tracks:
            raise AssertionError(
                "new-track canvas needs at least one real Lane"
            )
        visual = envelope.viewport_visual
        stack_bottom = max(
            track.geometry.y + track.geometry.height for track in tracks
        )
        window_x = (
            128
            + visual.framing_inset_x
            + Fraction(time.to_fraction())
            * projection._pixels_per_second
            * visual.scale_x
            - visual.pixel_scroll_x
        )
        window_y = float(stack_bottom - visual.pixel_scroll_y) + offset
        quick_view = adapter._quick_view
        if quick_view is None:
            raise AssertionError("Timeline has no embedded Qt Quick window")
        if window_y >= float(quick_view.size().height()):
            raise AssertionError(
                "the new-track canvas is not visible; the test window is too "
                "short or the Track stack fills it"
            )
        return QPointF(float(window_x), window_y)

    def new_track_canvas_global_point(
        self,
        time: Any,
        *,
        offset: float = 16.0,
    ) -> Any:
        return self.global_point_for_window_point(
            self.new_track_canvas_window_point(time, offset=offset)
        )

    def bottom_edge_global_point(
        self,
        time: Any,
        *,
        margin_from_bottom: float = 8.0,
    ) -> Any:
        """Global point inside the editing canvas bottom autoscroll zone."""

        from fractions import Fraction
        from PySide6.QtCore import QPointF

        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        layout = adapter._scrollbar_layout
        if envelope is None or projection is None or layout is None:
            raise AssertionError("Timeline has no active render envelope or layout")
        visual = envelope.viewport_visual
        window_x = (
            128
            + visual.framing_inset_x
            + Fraction(time.to_fraction())
            * projection._pixels_per_second
            * visual.scale_x
            - visual.pixel_scroll_x
        )
        window_y = max(
            float(envelope.snapshot.ruler.geometry.height),
            float(layout.inner_height) - margin_from_bottom,
        )
        return self.global_point_for_window_point(
            QPointF(float(window_x), window_y)
        )

    def placement_ghost(self) -> dict[str, Any]:
        """Return the current placement ghost projection, if any."""

        return dict(self.qml_root.property("placementVisual") or {})

    def placement_ghost_geometry(self) -> dict[str, Any]:
        """Observe the single rendered placement ghost QML item."""

        item = self._quick_item("timelinePlacementGhost")
        return {
            "x": float(item.x()),
            "y": float(item.y()),
            "width": float(item.width()),
            "height": float(item.height()),
            "visible": bool(item.isVisible()),
            "valid": bool(item.property("ghostValid")),
            "linked": bool(item.property("ghostLinked")),
            "themeToken": str(item.property("ghostThemeToken") or ""),
        }

    def placement_ghost_count(self) -> int:
        """Number of rendered placement ghosts; there is exactly one owner."""

        from PySide6.QtQuick import QQuickItem

        return len(
            self.qml_root.findChildren(
                QQuickItem,
                "timelinePlacementGhost",
            )
        )

    def placement_ghost_new_track_hint_visible(self) -> bool:
        """Whether the ghost says the drop will create the default Track(s)."""

        return self.move_new_track_hint_visible()

    def move_new_track_hint_visible(self) -> bool:
        """Whether the existing Clip Move previews a new Track."""

        from PySide6.QtCore import QObject
        from PySide6.QtQuick import QQuickItem

        repeater = self.qml_root.findChild(
            QObject, "timelineDragPlacementPreviews"
        )
        if repeater is None:
            return False
        for index in range(repeater.property("count")):
            overlay = self._repeater_item(repeater, index)
            if overlay is None:
                continue
            hint = overlay.findChild(QQuickItem, "timelineDragNewTrackHint")
            if hint is not None and hint.isVisible():
                return True
        return False

    def placement_ghost_new_track_hint_text(self) -> str:
        """The localized new-Track hint the ghost currently shows."""

        from PySide6.QtCore import QObject
        from PySide6.QtQuick import QQuickItem

        repeater = self.qml_root.findChild(
            QObject, "timelineDragPlacementPreviews"
        )
        for index in range(repeater.property("count")):
            frame = self._repeater_item(repeater, index)
            hint = frame.findChild(QQuickItem, "timelineDragNewTrackHint")
            if hint is not None and hint.isVisible():
                return str(hint.property("text") or "")
        return ""

    def new_track_band(self) -> Any:
        """Return the projected reserved band above the video band.

        ``TE-REQ-156``: the band is presentation state of the accepted render
        envelope, so the driver reads it there instead of re-deriving geometry.
        """

        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        return envelope.snapshot.new_track_band

    def new_track_band_window_point(self, time: Any) -> Any:
        """Quick-window point inside the reserved new-Track band."""

        from fractions import Fraction

        from PySide6.QtCore import QPointF

        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        if envelope is None or projection is None:
            raise AssertionError("Timeline has no active render envelope")
        band = envelope.snapshot.new_track_band
        if band is None:
            raise AssertionError(
                "this Timeline has no reserved new-Track band"
            )
        visual = envelope.viewport_visual
        window_x = (
            128
            + visual.framing_inset_x
            + Fraction(time.to_fraction())
            * projection._pixels_per_second
            * visual.scale_x
            - visual.pixel_scroll_x
        )
        window_y = (
            float(band.y - visual.pixel_scroll_y)
            + float(band.height) / 2
        )
        return QPointF(float(window_x), window_y)

    def new_track_band_global_point(self, time: Any) -> Any:
        return self.global_point_for_window_point(
            self.new_track_band_window_point(time)
        )

    def new_track_band_geometry(self) -> dict[str, Any]:
        """Observe the rendered band strip in the leaf.

        ``inViewport`` says whether the scrolled band is currently inside the
        Timeline body, which is the real reachability condition; the QML
        ``visible`` property stays true while the band is scrolled out.
        """

        item = self._quick_item("timelineNewTrackBand")
        rect = self._quick_item_window_rect(item)
        viewport = self._quick_item_window_rect(
            self._quick_item("timelineBodyViewport")
        )
        top = viewport["y"]
        bottom = viewport["y"] + viewport["height"]
        rect["inViewport"] = (
            rect["y"] + rect["height"] > top and rect["y"] < bottom
        )
        rect["dragOver"] = bool(item.property("dragOver"))
        rect["dragAccepted"] = bool(item.property("dragAccepted"))
        return rect

    def new_track_band_hint_text(self) -> str:
        """The localized label the band's own track head shows."""

        item = self._quick_item("timelineNewTrackHeaderLabel")
        return str(item.property("text") or "")

    def new_track_band_hint_visible(self) -> bool:
        label = self._quick_item("timelineNewTrackHeaderLabel")
        header = self._quick_item("timelineNewTrackHeader")
        return bool(label.isVisible() and header.isVisible())

    def media_drag_active(self) -> bool:
        return bool(self.root.media_drag_active)

    def media_drop_placement(self) -> Any:
        """Return the adapter's last resolved placement, if any."""

        return self.root.media_drop_placement()

    def send_media_drag_leave(self) -> None:
        """Deliver a real Leave event from the embedded Timeline window."""

        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication

        quick = self.root._quick_view
        if quick is None:
            raise AssertionError("Timeline has no embedded Qt Quick window")
        QApplication.sendEvent(quick, QEvent(QEvent.Type.Leave))
        self.process_events()

    def cancel_media_drag_with_escape(self) -> None:
        """Cancel an active drag with a real Escape key at the embedded window."""

        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QApplication

        quick = self.root._quick_view
        if quick is None:
            raise AssertionError("Timeline has no embedded Qt Quick window")
        event = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(quick, event)
        self.process_events()

    def click_clip_frame(self, clip_id: str, fraction: float = 0.5) -> None:
        """Click one card interior frame with a real pointer press/release."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        point = self.card_body_point(clip_id, fraction)
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def double_click_clip_frame(
        self, clip_id: str, fraction: float = 0.5
    ) -> None:
        """Double-click one card body with real pointer input."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        point = self.card_body_point(clip_id, fraction)
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        QTest.mouseDClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def press_clip_frame(self, clip_id: str, fraction: float = 0.5) -> None:
        """Press one card interior frame and retain the pointer capture."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        point = self.card_body_point(clip_id, fraction)
        self._timeline_drag_pointer = point
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def press_clip_content_x(self, clip_id: str, content_x: Any) -> Any:
        """Press one card at an exact content x; return the window point."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        left, top, _width, height, card = self._card_window_box(clip_id)
        fraction = (content_x - card.geometry.x) / card.geometry.width
        point = QPoint(
            round(left + float(card.geometry.width) * float(fraction)),
            round(top + height / 2),
        )
        self._timeline_drag_pointer = point
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()
        return point

    def release_clip_frame(self, clip_id: str, fraction: float = 0.5) -> None:
        """Release one retained razor press at the same card frame."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self._timeline_drag_pointer = None
        point = self.card_body_point(clip_id, fraction)
        QTest.mouseRelease(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def cancel_blade_with_escape(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self._timeline_drag_pointer = None
        QTest.keyClick(self.root, Qt.Key.Key_Escape)
        self.process_events()

    def _timeline_track_lane_center(self, index: int) -> Any:
        from PySide6.QtCore import QPointF

        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        tracks = envelope.snapshot.tracks
        if index < 0 or index >= len(tracks):
            raise IndexError(f"rendered track index out of range: {index}")
        track = tracks[index]
        visual = envelope.viewport_visual
        top = float(track.geometry.y) - float(visual.pixel_scroll_y)
        return QPointF(0.0, top + float(track.geometry.height) / 2.0)

    def visible_track_count(self) -> int:
        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        return len(envelope.snapshot.tracks)

    def visible_track_ids(self) -> tuple[str, ...]:
        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        if envelope is None or projection is None:
            raise AssertionError("Timeline has no active render projection")
        return tuple(
            str(projection._resolve_track_target(track.visual_key).track_id)
            for track in envelope.snapshot.tracks
        )

    def track_index(self, track_id: str) -> int:
        ids = self.visible_track_ids()
        if track_id not in ids:
            raise AssertionError(
                f"track {track_id!r} is not visible; rendered={ids!r}"
            )
        return ids.index(track_id)

    def track_window_bounds(self, track_id: str) -> tuple[float, float]:
        """Return the (top, bottom) window y of one rendered Track lane."""

        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        if envelope is None or projection is None:
            raise AssertionError("Timeline has no active render projection")
        visual = envelope.viewport_visual
        for track in envelope.snapshot.tracks:
            resolved = str(
                projection._resolve_track_target(track.visual_key).track_id
            )
            if resolved != track_id:
                continue
            top = float(track.geometry.y - visual.pixel_scroll_y)
            return top, top + float(track.geometry.height)
        raise AssertionError(f"track {track_id!r} is not rendered")

    def drag_overlay_visual_keys(self) -> tuple[str, ...]:
        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            return ()
        return tuple(
            visual.visual_key for visual in envelope.drag_overlay.clips
        )

    def rendered_card_keys(self) -> tuple[str, ...]:
        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        return tuple(card.visual_key for card in envelope.snapshot.cards)

    def selected_card_tokens(self) -> dict[str, frozenset[str]]:
        """Return the published selection tokens keyed by card visual key."""

        envelope = self.root._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        return {
            clip.visual_key: clip.tokens
            for clip in envelope.selection_visual.clips
        }

    def card_key_for_clip(self, clip_id: str) -> str:
        """Resolve the rendered card visual key that owns one Clip."""

        projection = self.root._render_owner.projection
        if projection is None:
            raise AssertionError("Timeline has no render projection")
        return str(projection._resolve_visual_key(clip_id))

    def rendered_card_geometry(self, visual_key: str) -> dict[str, Any]:
        """Observe the real rendered QML card item for one visual key."""

        from PySide6.QtCore import QObject

        repeater = self.qml_root.findChild(QObject, "timelineCards")
        if repeater is None:
            raise AssertionError("Timeline has no rendered card repeater")
        count = repeater.property("count")
        if isinstance(count, bool) or not isinstance(count, int):
            raise AssertionError("Timeline card count is not an integer")
        item = None
        for index in range(count):
            candidate = self._repeater_item(repeater, index)
            if candidate is None:
                continue
            if str(candidate.objectName()) == f"timelineCard-{visual_key}":
                item = candidate
                break
        if item is None:
            raise AssertionError(
                f"Timeline has no rendered card for {visual_key!r}"
            )
        return {
            "x": float(item.x()),
            "y": float(item.y()),
            "width": float(item.width()),
            "height": float(item.height()),
            "visible": bool(item.isVisible()),
        }

    def open_product_edit_menu(self) -> None:
        """Open the real Product > Edit submenu with real pointer input."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        window = self.root.window()
        chrome = window._window_chrome
        product_menu = chrome.product_menu
        edit_menu = chrome.edit_menu
        button = chrome.titlebar.product_menu_button
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        self.wait_for(
            lambda: product_menu.isVisible(),
            description="Product menu to open",
        )
        # A real pointer click on the Edit row opens the submenu.
        edit_point = product_menu.actionGeometry(edit_menu.menuAction()).center()
        QTest.mouseMove(product_menu, edit_point)
        QTest.mouseClick(
            product_menu,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            edit_point,
        )
        self.wait_for(
            lambda: edit_menu.isVisible(),
            description="Edit submenu to open",
        )

    def click_edit_menu_action(self, key: str) -> None:
        """Click one Product > Edit action with real pointer input."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        window = self.root.window()
        edit_menu = window._window_chrome.edit_menu
        action = window._actions[key]
        point = QPoint(edit_menu.actionGeometry(action).center())
        QTest.mouseMove(edit_menu, point)
        QTest.mousePress(
            edit_menu,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        QTest.mouseRelease(
            edit_menu,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def click_split_menu_action(self) -> None:
        """Click the Split action with real pointer input in the open menu."""

        self.click_edit_menu_action("split")

    def click_detach_menu_action(self) -> None:
        """Click the Detach All Elements action with real pointer input."""

        self.click_edit_menu_action("detach")

    def dismiss_product_menu(self) -> None:
        """Exit an open Product/Edit menu with real Escape keys."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        window = self.root.window()
        chrome = window._window_chrome
        product_menu = chrome.product_menu
        edit_menu = chrome.edit_menu
        # A submenu consumes the first Escape to return to its parent menu; keep
        # sending real Escape keys until the whole Product menu is closed.
        for _ in range(4):
            if not product_menu.isVisible():
                break
            popup = QApplication.activePopupWidget()
            if popup is None:
                popup = edit_menu if edit_menu.isVisible() else product_menu
            QTest.keyClick(popup, Qt.Key.Key_Escape)
            self.process_events()
        self.wait_for(
            lambda: not product_menu.isVisible(),
            description="Product menu to close after Escape",
        )

    def split_from_product_menu(self) -> None:
        """Open the real Product > Edit menu and click the Split action."""

        self.open_product_edit_menu()
        self.click_split_menu_action()
        self.dismiss_product_menu()

    def detach_from_product_menu(self) -> None:
        """Open the real Product > Edit menu and click Detach All Elements."""

        self.open_product_edit_menu()
        self.click_detach_menu_action()
        self.dismiss_product_menu()

    def copy_clips_from_product_menu(self) -> None:
        """Open the real Product > Edit menu and click Copy Clips."""

        self.open_product_edit_menu()
        self.click_edit_menu_action("copy")
        self.dismiss_product_menu()

    def paste_clips_from_product_menu(self) -> None:
        """Open the real Product > Edit menu and click Paste Clips."""

        self.open_product_edit_menu()
        self.click_edit_menu_action("paste")
        self.dismiss_product_menu()

    def duplicate_clips_from_product_menu(self) -> None:
        """Open the real Product > Edit menu and click Duplicate Clips."""

        self.open_product_edit_menu()
        self.click_edit_menu_action("duplicate")
        self.dismiss_product_menu()

    def edit_action(self, key: str):
        """Return one real Product > Edit action by key."""

        window = self.root.window()
        action = window._actions[key]
        edit_menu = window._window_chrome.edit_menu
        assert action in edit_menu.actions()
        return action

    def edit_action_status_tip(self, key: str) -> str:
        return str(self.edit_action(key).statusTip())

    def press_clipboard_shortcut(self, key: str) -> None:
        """Send the real window shortcut for copy / paste / duplicate."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        if key == "copy":
            QTest.keyClick(
                self.root.window(),
                Qt.Key.Key_C,
                Qt.KeyboardModifier.ControlModifier,
            )
        elif key == "paste":
            QTest.keyClick(
                self.root.window(),
                Qt.Key.Key_V,
                Qt.KeyboardModifier.ControlModifier,
            )
        elif key == "duplicate":
            QTest.keyClick(
                self.root.window(),
                Qt.Key.Key_D,
                Qt.KeyboardModifier.ControlModifier,
            )
        else:
            raise AssertionError(f"unknown clipboard shortcut: {key}")
        self.process_events()

    def press_clip_body(self, clip_id: str) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        point = self._card_edge_point(clip_id)
        self._timeline_drag_pointer = QPoint(
            round(point.x()),
            round(point.y()),
        )
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            self._timeline_drag_pointer,
        )
        self.process_events()

    def move_drag_pointer(self, dx: float = 0.0, dy: float = 0.0) -> None:
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        if self._timeline_drag_pointer is None:
            raise AssertionError("Timeline has no active semantic drag press")
        point = QPoint(
            round(self._timeline_drag_pointer.x() + dx),
            round(self._timeline_drag_pointer.y() + dy),
        )
        self._timeline_drag_pointer = point
        QTest.mouseMove(self.quick_view, point)
        self.process_events()

    def move_drag_pointer_to_track(
        self,
        track_index: int,
        *,
        dx: float = 0.0,
    ) -> None:
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        if self._timeline_drag_pointer is None:
            raise AssertionError("Timeline has no active semantic drag press")
        lane = self._timeline_track_lane_center(track_index)
        point = QPoint(
            round(self._timeline_drag_pointer.x() + dx),
            round(lane.y()),
        )
        self._timeline_drag_pointer = point
        QTest.mouseMove(self.quick_view, point)
        self.process_events()

    def move_drag_pointer_to_lane_time(
        self,
        track_index: int,
        time: Any,
    ) -> None:
        """Move the held pointer to one exact frame time on a rendered lane.

        This drives the real pointer to the same window position the adapter
        derives its transient overlay from, so a test can assert the overlay
        follows the pointer instead of a press-time gap boundary.
        """

        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        if self._timeline_drag_pointer is None:
            raise AssertionError("Timeline has no active semantic drag press")
        point = self.lane_window_point(track_index, time)
        target = QPoint(round(point.x()), round(point.y()))
        self._timeline_drag_pointer = target
        QTest.mouseMove(self.quick_view, target)
        self.process_events()

    def move_drag_pointer_to_window_point(self, point: Any) -> None:
        """Move the held pointer to one absolute quick-window position."""

        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        if self._timeline_drag_pointer is None:
            raise AssertionError("Timeline has no active semantic drag press")
        target = QPoint(round(point.x()), round(point.y()))
        self._timeline_drag_pointer = target
        QTest.mouseMove(self.quick_view, target)
        self.process_events()

    def ruler_window_point(self, time: Any) -> Any:
        """Quick-window point inside the real ruler band for one time."""

        from fractions import Fraction

        from PySide6.QtCore import QPointF

        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        if envelope is None or projection is None:
            raise AssertionError("Timeline has no active render envelope")
        visual = envelope.viewport_visual
        window_x = (
            128
            + visual.framing_inset_x
            + Fraction(time.to_fraction())
            * projection._pixels_per_second
            * visual.scale_x
            - visual.pixel_scroll_x
        )
        window_y = float(envelope.snapshot.ruler.geometry.height) / 2.0
        return QPointF(float(window_x), window_y)

    def gutter_window_point(self, track_index: int) -> Any:
        """Quick-window point inside the track-header gutter for one lane."""

        from PySide6.QtCore import QPointF

        lane = self._timeline_track_lane_center(track_index)
        return QPointF(8.0, float(lane.y()))

    def click_ruler(self, time: Any) -> None:
        """Click the real ruler band at one exact time (discrete Program seek)."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        point = self.ruler_window_point(time)
        self._timeline_drag_pointer = None
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(round(point.x()), round(point.y())),
        )
        self.process_events()

    def focus_timeline(self) -> None:
        """Return keyboard command focus to the Timeline panel.

        The Time ruler belongs to the Timeline, so clicking it at the current
        Program position keeps the playhead and hands command focus back after
        the user worked in another panel (for example a Source Monitor track
        target).
        """

        self.click_ruler(self.playhead())

    def press_ruler(self, time: Any) -> None:
        """Press the real ruler band at one exact time."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        point = self.ruler_window_point(time)
        self._timeline_drag_pointer = QPoint(
            round(point.x()),
            round(point.y()),
        )
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            self._timeline_drag_pointer,
        )
        self.process_events()

    def press_playhead_in_track(self, track_index: int = 0) -> None:
        """Press the visible playhead line inside a real track lane."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        point = self.ruler_window_point(self.playhead())
        lane = self._timeline_track_lane_center(track_index)
        self._timeline_drag_pointer = QPoint(round(point.x()), round(lane.y()))
        QTest.mouseMove(self.quick_view, self._timeline_drag_pointer)
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            self._timeline_drag_pointer,
        )
        self.process_events()

    def move_ruler_pointer_to(self, time: Any) -> None:
        """Move the held ruler pointer to one exact time (continuous scrub)."""

        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        if self._timeline_drag_pointer is None:
            raise AssertionError("Timeline has no active semantic ruler press")
        point = self.ruler_window_point(time)
        target = QPoint(round(point.x()), round(point.y()))
        self._timeline_drag_pointer = target
        QTest.mouseMove(self.quick_view, target)
        self.process_events()

    def move_playhead_in_track_to(
        self, time: Any, track_index: int = 0
    ) -> None:
        """Move a held playhead pointer along a real track lane."""

        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        if self._timeline_drag_pointer is None:
            raise AssertionError("Timeline has no active playhead press")
        point = self.ruler_window_point(time)
        lane = self._timeline_track_lane_center(track_index)
        target = QPoint(round(point.x()), round(lane.y()))
        self._timeline_drag_pointer = target
        QTest.mouseMove(self.quick_view, target)
        self.process_events()

    def release_ruler_pointer(self) -> None:
        self.release_drag_pointer()

    def playhead_window_fraction(self) -> float:
        """Return the accepted playhead position as a fraction of the body.

        ``0.0`` is the left edge of the visible editing canvas after the fixed
        gutter and framing inset; ``1.0`` is its right edge. It reads the exact
        accepted viewport and projection, never a pixel guess.
        """

        adapter = self.root
        envelope = adapter._input_envelope()
        layout = adapter._scrollbar_layout
        if envelope is None or layout is None:
            raise AssertionError("Timeline has no active render envelope")
        from movix.ui.viewmodel._timeline_render_projection import (
            TIMELINE_GUTTER_WIDTH,
        )

        inset = float(adapter._viewport_framing_inset(envelope))
        body_left = float(TIMELINE_GUTTER_WIDTH) + inset
        canvas_width = (
            float(layout.inner_width) - float(TIMELINE_GUTTER_WIDTH) - 2 * inset
        )
        if canvas_width <= 0:
            raise AssertionError("Timeline has no visible editing canvas")
        center = float(adapter._playhead_window_x(envelope))
        return (center - body_left) / canvas_width

    def viewport_offset_x(self) -> Any:
        """Return the accepted horizontal viewport offset (session-only)."""

        envelope = self.root._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        return envelope.viewport.offset_x

    def release_drag_pointer(
        self,
        dx: float = 0.0,
        dy: float = 0.0,
    ) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        if self._timeline_drag_pointer is None:
            raise AssertionError("Timeline has no active semantic drag press")
        point = QPoint(
            round(self._timeline_drag_pointer.x() + dx),
            round(self._timeline_drag_pointer.y() + dy),
        )
        self._timeline_drag_pointer = None
        QTest.mouseRelease(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def cancel_drag_with_escape(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self._timeline_drag_pointer = None
        QTest.keyClick(self.root, Qt.Key.Key_Escape)
        self.process_events()

    def rendered_marker_ids(self) -> tuple[str, ...]:
        from PySide6.QtCore import QObject

        repeater = self.qml_root.findChild(QObject, "timelineMarkers")
        if repeater is None:
            return ()
        count = repeater.property("count")
        if isinstance(count, bool) or not isinstance(count, int):
            raise AssertionError("Timeline marker count is not an integer")
        ids: list[str] = []
        for index in range(count):
            item = self._repeater_item(repeater, index)
            if item is None:
                raise AssertionError(f"Timeline marker {index} is missing")
            name = item.objectName()
            ids.append(name[len("timelineMarker-") :])
        return tuple(ids)

    def marker_summary(self) -> str:
        value = self.qml_root.property("renderedMarkerSummary")
        return "" if value is None else str(value)

    def marker_color_token(self, marker_id: str) -> str:
        projection = self.qml_root.property("projection")
        if not isinstance(projection, dict):
            return ""
        for marker in projection.get("markers", []):
            if marker.get("markerId") == marker_id:
                return str(marker.get("colorToken") or "")
        return ""

    def _marker_pin(self, marker_id: str) -> Any:
        from PySide6.QtCore import QObject

        repeater = self.qml_root.findChild(QObject, "timelineMarkers")
        if repeater is None:
            raise AssertionError("Timeline has no marker repeater")
        count = repeater.property("count")
        for index in range(count):
            item = self._repeater_item(repeater, index)
            if item is not None and item.objectName() == f"timelineMarker-{marker_id}":
                return item
        raise AssertionError(f"Timeline has no rendered marker {marker_id!r}")

    def _marker_point(self, marker_id: str) -> Any:
        from PySide6.QtCore import QPoint, QPointF

        pin = self._marker_pin(marker_id)
        point = pin.mapToItem(
            self.qml_root,
            QPointF(pin.width() / 2, 6.0),
        )
        return QPoint(round(point.x()), round(point.y()))

    def click_marker(self, marker_id: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            self._marker_point(marker_id),
        )
        self.process_events()

    def press_marker(self, marker_id: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        point = self._marker_point(marker_id)
        self._timeline_drag_pointer = point
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def move_marker_pointer(self, dx: float) -> None:
        self.move_drag_pointer(dx=dx, dy=0.0)

    def release_marker_pointer(self, dx: float = 0.0) -> None:
        self.release_drag_pointer(dx=dx, dy=0.0)

    def selected_marker_id(self) -> str:
        value = self.qml_root.property("markerSelectionId")
        return "" if value is None else str(value)

    def marker_drag_active(self) -> bool:
        drag = self.qml_root.property("markerDrag")
        return isinstance(drag, dict) and drag.get("active") is True

    def open_marker_menu(self, marker_id: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier,
            self._marker_point(marker_id),
        )
        self.process_events()

    def open_ruler_marker_menu(self, content_pixels: float) -> None:
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtTest import QTest

        area = self._quick_item("timelineRulerMarkerMenuArea")
        scale = float(
            self.qml_root.property("projectionViewport")["scaleX"]
        )
        point = area.mapToItem(
            self.qml_root,
            QPointF(content_pixels * scale, 6.0),
        )
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(round(point.x()), round(point.y())),
        )
        self.process_events()

    def marker_menu_action_labels(self) -> tuple[str, ...]:
        from PySide6.QtCore import QObject
        from PySide6.QtQuick import QQuickItem

        repeater = self.qml_root.findChild(QObject, "timelineMarkerActionRows")
        if repeater is None:
            return ()
        count = repeater.property("count")
        labels: list[str] = []
        for index in range(count):
            row = self._repeater_item(repeater, index)
            if row is None:
                continue
            for child in row.findChildren(QQuickItem):
                text = child.property("text")
                if isinstance(text, str) and text:
                    labels.append(text)
                    break
        return tuple(labels)

    def click_marker_action(self, action: str) -> None:
        from PySide6.QtCore import QObject

        menu = self._quick_item("timelineMarkerActionsMenu")
        repeater = menu.findChild(QObject, "timelineMarkerActionRows")
        if repeater is None:
            raise AssertionError("marker action menu has no action repeater")
        count = repeater.property("count")
        target_name = f"timelineMarkerAction-{action}"
        row = None
        for index in range(count):
            item = self._repeater_item(repeater, index)
            if item is not None and item.objectName() == target_name:
                row = item
                break
        if row is None:
            raise AssertionError(f"marker action menu has no action row: {action}")
        self._click_quick_item(row, description=f"marker action {action!r}")

    def rename_marker(
        self,
        marker_id: str,
        value: str | None,
        *,
        accept: bool = True,
        before_gesture: Callable[[], None] | None = None,
    ) -> None:
        """Rename a Sequence marker through its real text prompt.

        ``before_gesture`` runs after the answer is armed and before the menu
        action is clicked (see ``set_main_track``).
        """

        self.open_marker_menu(marker_id)

        rename = _InputDialogAnswer(
            description="Rename Marker dialog",
            value=value,
            accept=accept,
            owner=self.root.window(),
        )
        rename.arm()
        if before_gesture is not None:
            before_gesture()
        try:
            self.click_marker_action("rename")
            self.wait_for(
                lambda: rename.finished,
                description="Rename Marker dialog interaction to finish",
                observe=rename.observe,
                timeout_ms=_MODAL_DIALOG_WAIT_MS,
            )
        finally:
            rename.stop()
        rename.raise_error()

    def drag_clip_to_track(
        self,
        clip_id: str,
        *,
        target_track_index: int,
        delta_pixels: float = 0.0,
        intermediate_track_indices: tuple[int, ...] = (),
        cancel: bool = False,
        release: bool = True,
    ) -> None:
        """Drive one real Qt press/move/release body move across lanes."""

        self.press_clip_body(clip_id)
        for index in intermediate_track_indices:
            self.move_drag_pointer_to_track(index, dx=delta_pixels)
        self.move_drag_pointer_to_track(
            target_track_index,
            dx=0.0 if intermediate_track_indices else delta_pixels,
        )
        if cancel:
            self.cancel_drag_with_escape()
            return
        if release:
            self.release_drag_pointer()

    def press_clip_edge(self, clip_id: str, edge: str) -> None:
        """Press one real Clip edge handle and retain the pointer capture."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        if edge not in ("start", "end"):
            raise ValueError("edge must be 'start' or 'end'")
        point = self._card_edge_point(clip_id, edge=edge)
        self._timeline_drag_pointer = QPoint(round(point.x()), round(point.y()))
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            self._timeline_drag_pointer,
        )
        self.process_events()

    def trim_clip_start(self, clip_id: str, delta_pixels: float) -> None:
        """Drive one real Qt press/move/release left-edge trim."""

        self.press_clip_edge(clip_id, "start")
        self.move_drag_pointer(dx=delta_pixels)
        self.release_drag_pointer()

    def trim_clip_end(
        self,
        clip_id: str,
        delta_pixels: float,
        *,
        observe: object | None = None,
    ) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        point = self._card_edge_point(clip_id, edge="end")
        start_pt = QPoint(round(point.x()), round(point.y()))
        end_pt = QPoint(round(point.x() + delta_pixels), round(point.y()))

        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            start_pt,
        )
        self.process_events()
        QTest.mouseMove(
            self.quick_view,
            end_pt,
        )
        self.process_events()
        if observe is not None:
            # Called while the trim handle is still held.
            observe()
        QTest.mouseRelease(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            end_pt,
        )
        self.process_events()

    def ripple_trim_clip_start(
        self,
        clip_id: str,
        delta_pixels: float,
        *,
        cancel: bool = False,
    ) -> None:
        """Drive one real Ctrl+left-edge press/move/release ripple trim."""

        self._advanced_edge_drag(clip_id, "start", delta_pixels, cancel=cancel)

    def ripple_trim_clip_end(
        self,
        clip_id: str,
        delta_pixels: float,
        *,
        cancel: bool = False,
    ) -> None:
        """Drive one real Ctrl+right-edge press/move/release ripple trim."""

        self._advanced_edge_drag(clip_id, "end", delta_pixels, cancel=cancel)

    def roll_trim(
        self,
        clip_id: str,
        delta_pixels: float,
        *,
        cancel: bool = False,
    ) -> None:
        """Drive one real Ctrl+shared-seam press/move/release roll trim.

        The press lands one logical pixel left of the left Clip's end so the
        shared-seam disambiguation resolves the exact left Clip.
        """

        self._advanced_edge_drag(
            clip_id,
            "end",
            delta_pixels,
            press_offset=-1.0,
            cancel=cancel,
        )

    def _advanced_edge_drag(
        self,
        clip_id: str,
        edge: str,
        delta_pixels: float,
        *,
        press_offset: float = 0.0,
        cancel: bool = False,
    ) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        modifier = Qt.KeyboardModifier.ControlModifier
        point = self._card_edge_point(clip_id, edge=edge)
        start_pt = QPoint(
            round(point.x() + press_offset), round(point.y())
        )
        end_pt = QPoint(
            round(point.x() + press_offset + delta_pixels),
            round(point.y()),
        )
        self._timeline_drag_pointer = start_pt
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            modifier,
            start_pt,
        )
        self.process_events()
        self.move_drag_pointer(dx=delta_pixels)
        if cancel:
            self.cancel_drag_with_escape()
            return
        QTest.mouseRelease(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            modifier,
            end_pt,
        )
        self._timeline_drag_pointer = None
        self.process_events()

    def slip_clip(
        self,
        clip_id: str,
        delta_pixels: float,
        *,
        cancel: bool = False,
    ) -> None:
        """Drive one real Ctrl+body press/move/release slip gesture."""

        self._advanced_body_drag(
            clip_id,
            delta_pixels,
            slide=False,
            cancel=cancel,
        )

    def slide_clip(
        self,
        clip_id: str,
        delta_pixels: float,
        *,
        cancel: bool = False,
    ) -> None:
        """Drive one real Ctrl+Shift+body press/move/release slide gesture."""

        self._advanced_body_drag(
            clip_id,
            delta_pixels,
            slide=True,
            cancel=cancel,
        )

    def _advanced_body_drag(
        self,
        clip_id: str,
        delta_pixels: float,
        *,
        slide: bool,
        cancel: bool = False,
    ) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        modifier = Qt.KeyboardModifier.ControlModifier
        if slide:
            modifier |= Qt.KeyboardModifier.ShiftModifier
        self.press_advanced_body(clip_id, slide=slide)
        self.move_drag_pointer(dx=delta_pixels)
        if cancel:
            self.cancel_drag_with_escape()
            return
        point = self._card_edge_point(clip_id)
        end_pt = QPoint(
            round(point.x() + delta_pixels), round(point.y())
        )
        QTest.mouseRelease(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            modifier,
            end_pt,
        )
        self._timeline_drag_pointer = None
        self.process_events()

    def press_advanced_body(
        self,
        clip_id: str,
        *,
        slide: bool,
    ) -> None:
        """Press one card body with the slip/slide gesture modifier."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        modifier = Qt.KeyboardModifier.ControlModifier
        if slide:
            modifier |= Qt.KeyboardModifier.ShiftModifier
        point = self._card_edge_point(clip_id)
        self._timeline_drag_pointer = QPoint(round(point.x()), round(point.y()))
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            modifier,
            self._timeline_drag_pointer,
        )
        self.process_events()

    def drag_overlay_geometries(self) -> tuple[tuple[str, Any, Any], ...]:
        """Return (visual_key, x, width) for the active drag overlay."""

        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            return ()
        return tuple(
            (
                visual.visual_key,
                visual.geometry.x,
                visual.geometry.width,
            )
            for visual in envelope.drag_overlay.clips
        )

    def move_placement_previews(self) -> tuple[dict[str, Any], ...]:
        """Read the final drop frames presented by the real QML leaf."""

        raw = self.quick_view.rootObject().property("dragPlacementPreview")
        rows = raw.toVariant() if hasattr(raw, "toVariant") else raw
        return tuple(rows or ())

    def drag_overlay_geometry(self, visual_key: str) -> Any:
        """Return the full immutable geometry of one active drag overlay card."""

        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        for visual in envelope.drag_overlay.clips:
            if visual.visual_key == visual_key:
                return visual.geometry
        raise AssertionError(f"no drag overlay for visual key {visual_key!r}")

    def playhead(self) -> object:
        projection = self.root._render_owner.projection
        if projection is None:
            raise AssertionError("Timeline has no active projection")
        return projection._playhead

    def scrub_playhead_scene_x(self) -> Any:
        """Return the exact presentation-only scrub feedback x, or ``None``.

        This is the pointer-intent feedback, never the accepted Program
        position. ``None`` means no scrub feedback is being rendered.
        """

        return self.root._scrub_playhead_scene_x

    def rendered_scrub_playhead_active(self) -> bool:
        """Return whether the QML leaf is drawing the scrub feedback."""

        return bool(
            self.qml_root.property("renderedScrubPlayheadActive")
        )

    def rendered_scrub_playhead_scene_x(self) -> float:
        """Return the QML-drawn scrub feedback scene x (0 when inactive)."""

        return float(
            self.qml_root.property("renderedScrubPlayheadSceneX")
        )

    def authoritative_playhead_visible(self) -> bool:
        """Return whether the accepted-position playhead set is drawn."""

        return all(
            self._quick_item(name).isVisible()
            for name in (
                "timelinePlayheadHandle",
                "timelinePlayheadRulerStem",
                "timelinePlayheadLine",
            )
        )

    def scrub_playhead_visible(self) -> bool:
        """Return whether the pointer-feedback playhead set is drawn."""

        return all(
            self._quick_item(name).isVisible()
            for name in (
                "timelineScrubPlayheadHandle",
                "timelineScrubPlayheadRulerStem",
                "timelineScrubPlayheadLine",
            )
        )

    def visible_playhead_sets(self) -> tuple[str, ...]:
        """Return which complete playhead sets are currently visible.

        Exactly one set must be visible during a live ruler/playhead drag and
        only the authoritative set outside it; seeing both is ghosting.
        """

        sets: list[str] = []
        if self.authoritative_playhead_visible():
            sets.append("authoritative")
        if self.scrub_playhead_visible():
            sets.append("scrub")
        return tuple(sets)

    def viewport_scale(self) -> object:
        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        return envelope.viewport_visual.scale_x

    def viewport_scroll_x(self) -> object:
        """Return the accepted horizontal content scroll offset."""

        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        return envelope.viewport_visual.pixel_scroll_x

    def pointer_mode(self) -> str | None:
        """Return the active pointer mode, or ``None`` when no gesture is armed."""

        state = self.root._pointer_state
        return None if state is None else state.mode.value

    def pointer_visual_key(self) -> str | None:
        """Return the pointer primary's stable visual key, if a gesture is armed."""

        state = self.root._pointer_state
        return None if state is None else state.visual_key

    def selected_clip_ids(self) -> tuple[str, ...]:
        """Return the accepted ordered Clip selection."""

        return tuple(self.root._selected_clip_ids)

    def rendered_card_count(self) -> int:
        """Return the number of accepted visible Clip cards."""

        envelope = self.root._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        return len(envelope.snapshot.cards)

    def card_window_bounds(self, clip_id: str) -> tuple[float, float]:
        """Return the accepted (left, width) window geometry of one Clip card."""

        adapter = self.root
        envelope = adapter._input_envelope()
        projection = adapter._render_owner.projection
        if envelope is None or projection is None:
            raise AssertionError("Timeline has no active render envelope")
        visual_key = projection._resolve_visual_key(clip_id)
        card = next(
            (card for card in envelope.snapshot.cards if card.visual_key == visual_key),
            None,
        )
        if card is None:
            raise AssertionError(f"Timeline has no card for clip {clip_id!r}")
        left, _top, width, _height = adapter._card_window_geometry(card, envelope)
        return float(left), float(width)

    def card_visual_key(self, clip_id: str) -> str:
        """Return the accepted opaque visual key of one Clip card."""

        projection = self.root._render_owner.projection
        if projection is None:
            raise AssertionError("Timeline has no active projection")
        return str(projection._resolve_visual_key(clip_id))

    def wait_for_accepted_render_generation(self) -> None:
        """Wait until the leaf's input envelope is the newest render.

        A press is only meaningful once the renderer's latest projection has
        been accepted; otherwise the adapter correctly refuses the selection
        and overlay publish as stale.
        """

        self.wait_for(
            lambda: (
                self.root._input_envelope() is not None
                and self.root._input_envelope().render_generation
                == self.root._render_owner.render_generation
            ),
            description="Timeline to accept the newest render generation",
        )
        self.process_events()

    # -- functional-library drop feedback --------------------------------

    def library_drop_target_visual(self) -> dict[str, Any]:
        """Return the effect-drop outline currently published to the leaf."""

        value = self.qml_root.property("libraryDropTarget")
        return dict(value) if isinstance(value, dict) else {}

    def transition_drop_candidate_visual(self) -> dict[str, Any]:
        """Return the transition drop candidate currently drawn."""

        value = self.qml_root.property("transitionDropCandidate")
        return dict(value) if isinstance(value, dict) else {}

    # -- Clip volume lines -----------------------------------------------

    def card_child_item(self, clip_id: str, object_name: str) -> Any:
        """Return one rendered child item of a Clip card delegate.

        A ``Repeater`` delegate is a visual child, not a ``QObject`` child, so
        the lookup walks the rendered item tree instead of ``findChild``.
        """

        from PySide6.QtCore import QObject

        repeater = self.qml_root.findChild(QObject, "timelineCards")
        if repeater is None:
            raise AssertionError("Timeline has no rendered card repeater")
        count = repeater.property("count")
        if isinstance(count, bool) or not isinstance(count, int):
            raise AssertionError("Timeline card count is not an integer")
        target = f"timelineCard-{self.card_visual_key(clip_id)}"
        for index in range(count):
            candidate = self._repeater_item(repeater, index)
            if candidate is None:
                continue
            if str(candidate.objectName()) != target:
                continue
            return _rendered_descendant(candidate, object_name)
        raise AssertionError(f"Timeline has no rendered card for {clip_id!r}")

    def card_volume_lines(self, clip_id: str) -> tuple[dict[str, Any], ...]:
        """Return the projected volume lines of one Clip card."""

        visual_key = self.card_visual_key(clip_id)
        visuals = self.qml_root.property("cardVisuals")
        visual = visuals.get(visual_key) if isinstance(visuals, dict) else None
        if not isinstance(visual, dict):
            raise AssertionError(
                f"Timeline card {clip_id!r} has no projected visual"
            )
        return tuple(visual.get("audioLevels") or ())

    def card_volume_line_point(
        self,
        clip_id: str,
        *,
        index: int = 0,
        fraction: float = 0.5,
    ) -> Any:
        """Window point on one drawn volume line, from projected geometry."""

        from PySide6.QtCore import QPoint

        lines = self.card_volume_lines(clip_id)
        if not 0 <= index < len(lines):
            raise AssertionError(
                f"Clip {clip_id!r} has no volume line {index}"
            )
        line = lines[index]
        left, top, width, _height, _card = self._card_window_box(clip_id)
        y = (
            top
            + float(line["laneTop"])
            + float(line["laneHeight"]) * (1.0 - float(line["position"]))
        )
        return QPoint(round(left + width * fraction), round(y))

    def volume_line_pointer_visual(self) -> dict[str, Any]:
        """Return the hovered/dragged volume-line state the leaf draws."""

        value = self.qml_root.property("audioLevelPointer")
        return dict(value) if isinstance(value, dict) else {}

    def hover_card_volume_line(self, clip_id: str, *, index: int = 0) -> None:
        """Hover one volume line with the real pointer."""

        from PySide6.QtTest import QTest

        QTest.mouseMove(
            self.quick_view,
            self.card_volume_line_point(clip_id, index=index),
        )
        self.process_events()

    def drag_card_volume_line(
        self,
        clip_id: str,
        *,
        index: int = 0,
        delta_pixels: float = 0.0,
        cancel: bool = False,
        before_release: Any = None,
    ) -> None:
        """Drag one volume line vertically with real pointer input.

        A positive ``delta_pixels`` moves the pointer up (a louder level).
        ``before_release`` observes the in-flight presentation state, exactly
        the way a user would see it while holding the button.
        """

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        point = self.card_volume_line_point(clip_id, index=index)
        self._timeline_drag_pointer = point
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()
        target = QPoint(point.x(), round(point.y() - delta_pixels))
        self._timeline_drag_pointer = target
        QTest.mouseMove(self.quick_view, target)
        self.process_events()
        if before_release is not None:
            before_release()
        if cancel:
            QTest.keyClick(self.quick_view, Qt.Key.Key_Escape)
            self._timeline_drag_pointer = None
            self.process_events()
            return
        QTest.mouseRelease(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            target,
        )
        self._timeline_drag_pointer = None
        self.process_events()

    def double_click_caption_cue(
        self,
        visual_key: str,
        *,
        fraction: float = 0.5,
    ) -> None:
        """Double-click one drawn overlay rectangle with real input."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        point = self.caption_cue_window_point(visual_key, fraction=fraction)
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        QTest.mouseDClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def caption_cue_child_visible(
        self, visual_key: str, object_name: str,
    ) -> bool:
        """Return whether one drawn cue delegate child is visible."""

        from PySide6.QtCore import QObject
        from PySide6.QtQuick import QQuickItem

        repeater = self.qml_root.findChild(QObject, "timelineCaptionCues")
        if repeater is None:
            raise AssertionError("Timeline has no rendered caption cue repeater")
        count = repeater.property("count")
        if isinstance(count, bool) or not isinstance(count, int):
            raise AssertionError("Timeline caption cue count is not an integer")
        for index in range(count):
            candidate = self._repeater_item(repeater, index)
            if candidate is None:
                continue
            if str(candidate.objectName()) != f"timelineCaptionCue-{visual_key}":
                continue
            child = candidate.findChild(QQuickItem, object_name)
            return child is not None and child.isVisible()
        raise AssertionError(
            f"Timeline has no rendered cue {visual_key!r}"
        )

    def press_delete_key(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(self.root, Qt.Key.Key_Delete)
        self.process_events()

    def toggle_snap(self) -> None:
        """Click the real per-tab Snap toggle tool button."""

        from PySide6.QtWidgets import QToolButton

        button = self._control_root.findChild(
            QToolButton,
            "timeline-snap-button",
        )
        if button is None:
            raise AssertionError("Timeline has no Snap toggle button")
        self._click_widget(button, description="Timeline Snap toggle")

    def snap_enabled(self) -> bool:
        return bool(self.root.snap_enabled)

    def snap_inverted(self) -> bool:
        return bool(self.root.snap_inverted)

    def hold_snap_override(self) -> None:
        """Hold the agreed snap-invert modifier via real QTest keys."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyPress(self.root, Qt.Key.Key_Alt)
        self.process_events()

    def release_snap_override(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyRelease(self.root, Qt.Key.Key_Alt)
        self.process_events()

    def snap_feedback(self) -> dict[str, Any]:
        value = self.qml_root.property("snapFeedback")
        return dict(value) if isinstance(value, dict) else {}

    def rendered_snap_edge(self) -> str:
        value = self.qml_root.property("renderedSnapEdge")
        return "" if value is None else str(value)

    # -- caption cue ---------------------------------------------------

    def rendered_caption_cues(self) -> Any:
        """Return the accepted caption cue projections in the caption lanes."""

        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        return envelope.snapshot.caption_cues

    def rendered_caption_cue_keys(self) -> tuple[str, ...]:
        return tuple(
            cue.visual_key for cue in self.rendered_caption_cues()
        )

    def effect_overlay_visual_key(self, clip_id: str, effect_id: str) -> str:
        from movix.ui.viewmodel.timeline import _effect_overlay_identity

        return self.caption_cue_visual_key(
            _effect_overlay_identity(clip_id, effect_id),
        )

    def caption_cue_visual_key(self, cue_id: str) -> str:
        projection = self.root._render_owner.projection
        if projection is None:
            raise AssertionError("Timeline has no active projection")
        return str(projection._resolve_caption_cue_visual_key(cue_id))

    def caption_cue_target(self, visual_key: str) -> Any:
        projection = self.root._render_owner.projection
        if projection is None:
            raise AssertionError("Timeline has no active projection")
        return projection._resolve_caption_cue_target(visual_key)

    def caption_cue_rendered_geometry(self, visual_key: str) -> dict[str, Any]:
        """Observe the real rendered QML cue rectangle for one visual key."""

        return self._rendered_repeater_item_geometry(
            "timelineCaptionCues",
            f"timelineCaptionCue-{visual_key}",
        )

    def caption_cue_rendered_window_rect(
        self, visual_key: str,
    ) -> dict[str, Any]:
        """Observe one rendered cue rectangle in timeline window coordinates.

        The QML item is the rectangle the leaf really paints. Mapping its origin
        to the root item gives the same space ``QTest`` pointer positions use,
        so a test never has to re-derive the painted left edge from projection
        math or from a hit lane.
        """

        return self._quick_item_window_rect(
            self._rendered_repeater_item(
                "timelineCaptionCues",
                f"timelineCaptionCue-{visual_key}",
            )
        )

    def caption_cue_grip_rendered_window_rect(
        self, visual_key: str, *, edge: str,
    ) -> dict[str, Any]:
        """Observe one visible cue grip in timeline window coordinates."""

        from PySide6.QtQuick import QQuickItem

        if edge not in ("start", "end"):
            raise ValueError("edge must be 'start' or 'end'")
        name = (
            "timelineCaptionCueGripStart"
            if edge == "start"
            else "timelineCaptionCueGripEnd"
        )
        delegate = self._rendered_repeater_item(
            "timelineCaptionCues",
            f"timelineCaptionCue-{visual_key}",
        )
        grip = delegate.findChild(QQuickItem, name)
        if grip is None:
            raise AssertionError(
                f"Timeline cue {visual_key!r} has no rendered {name}"
            )
        return self._quick_item_window_rect(grip)

    def lane_rendered_geometry(self, track_visual_key: str) -> dict[str, Any]:
        """Observe one rendered Track lane in the same layer as the cues."""

        return self._rendered_repeater_item_geometry(
            "timelineTrackLanes",
            f"timelineTrackLane-{track_visual_key}",
        )

    def _rendered_repeater_item(
        self,
        repeater_name: str,
        object_name: str,
    ) -> Any:
        from PySide6.QtCore import QObject

        repeater = self.qml_root.findChild(QObject, repeater_name)
        if repeater is None:
            raise AssertionError(
                f"Timeline has no rendered repeater {repeater_name!r}"
            )
        count = repeater.property("count")
        if isinstance(count, bool) or not isinstance(count, int):
            raise AssertionError(
                f"Timeline {repeater_name} count is not an integer"
            )
        for index in range(count):
            candidate = self._repeater_item(repeater, index)
            if candidate is None:
                continue
            if str(candidate.objectName()) == object_name:
                return candidate
        raise AssertionError(
            f"Timeline has no rendered item {object_name!r}"
        )

    def _quick_item_window_rect(self, item: Any) -> dict[str, Any]:
        from PySide6.QtCore import QPointF

        top_left = item.mapToItem(self.qml_root, QPointF(0.0, 0.0))
        return {
            "x": float(top_left.x()),
            "y": float(top_left.y()),
            "width": float(item.width()),
            "height": float(item.height()),
            "visible": bool(item.isVisible()),
        }

    def _rendered_repeater_item_geometry(
        self,
        repeater_name: str,
        object_name: str,
    ) -> dict[str, Any]:
        item = self._rendered_repeater_item(repeater_name, object_name)
        return {
            "x": float(item.x()),
            "y": float(item.y()),
            "width": float(item.width()),
            "height": float(item.height()),
            "visible": bool(item.isVisible()),
        }

    def caption_cue_window_point(
        self,
        visual_key: str,
        *,
        fraction: float = 0.5,
    ) -> Any:
        """Window point inside one cue at ``fraction`` of its drawn width.

        The point comes from the same projection and viewport mapping the
        adapter hit-tests with, so nothing here is a screen-coordinate guess.
        """

        from fractions import Fraction

        from PySide6.QtCore import QPoint

        if not 0.0 <= fraction <= 1.0:
            raise ValueError("fraction must be between 0.0 and 1.0")
        adapter = self.root
        envelope = adapter._input_envelope()
        if envelope is None:
            raise AssertionError("Timeline has no active render envelope")
        cue = next(
            (
                item
                for item in envelope.snapshot.caption_cues
                if item.visual_key == visual_key
            ),
            None,
        )
        if cue is None:
            raise AssertionError(
                f"Timeline has no caption cue for {visual_key!r}"
            )
        left, top, width, height = adapter._caption_cue_window_geometry(
            cue,
            envelope,
        )
        # Integer QTest positions must stay inside fractional rendered edges.
        from math import ceil, floor

        x = round(float(left + width * Fraction(str(fraction))))
        x = max(ceil(left), min(x, floor(left + width)))
        return QPoint(x, round(float(top + height / 2)))

    def press_caption_cue(
        self,
        visual_key: str,
        *,
        fraction: float = 0.5,
    ) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        point = self.caption_cue_window_point(visual_key, fraction=fraction)
        self._timeline_drag_pointer = point
        QTest.mousePress(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def click_caption_cue(
        self,
        visual_key: str,
        *,
        fraction: float = 0.5,
    ) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        point = self.caption_cue_window_point(visual_key, fraction=fraction)
        self._timeline_drag_pointer = None
        QTest.mouseClick(
            self.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        self.process_events()

    def active_caption_cue_drag(self) -> bool:
        return bool(self.root.has_active_caption_cue_drag)

    def caption_cue_drag_visual(self) -> dict[str, Any]:
        value = self.qml_root.property("captionCueDrag")
        return dict(value) if isinstance(value, dict) else {}

    def caption_cue_pointer_visual(self) -> dict[str, Any]:
        value = self.qml_root.property("captionCuePointer")
        return dict(value) if isinstance(value, dict) else {}

    def selected_caption_cue_visual_key(self) -> str | None:
        """Return the accepted selected caption cue visual key, if any."""

        envelope = self.root._input_envelope()
        if envelope is None:
            return None
        return envelope.caption_selection

    def caption_cue_rendered_summary(self) -> str:
        value = self.qml_root.property("renderedCaptionCueSummary")
        return "" if value is None else str(value)

    def last_caption_cue_request(self) -> Any:
        return self.root.last_caption_cue_request


class PreviewDriver(QtSemanticDriver):
    """Drive Preview transport controls and expose its published state."""

    _monitor_segment = "program"
    # The pointer of one held playhead drag, so a test can observe the monitor
    # between the press and the release.
    _playhead_pointer: Any = None

    def _button(self, object_name: str) -> Any:
        from PySide6.QtWidgets import QPushButton, QToolButton

        button = self.root.findChild(QPushButton, object_name)
        if button is None:
            button = self.root.findChild(QToolButton, object_name)
        if button is None:
            raise AssertionError(f"Preview has no control {object_name!r}")
        return button

    def transport_state(self) -> dict[str, Any] | None:
        state = self.root.av_state
        if state is None:
            return None
        return {
            "position": state.position,
            "requested_playing": state.requested_playing,
            "playback_status": state.playback_status.value,
            "visual_status": state.visual_status.value,
        }

    def error_code(self) -> str | None:
        state = self.root.av_state
        if state is None or state.error is None:
            return None
        return state.error.code

    def error_message(self) -> str | None:
        state = self.root.av_state
        if state is None or state.error is None:
            return None
        return state.error.message

    def play_enabled(self) -> bool:
        return self._button("movix-preview-play-pause").isEnabled()

    def click_play(self) -> None:
        self._click_widget(
            self._button("movix-preview-play-pause"),
            description="Preview Play button",
        )

    def click_pause(self) -> None:
        self._click_widget(
            self._button("movix-preview-play-pause"),
            description="Preview Pause button",
        )

    def click_prev_frame(self) -> None:
        self._click_widget(
            self._button("movix-preview-prev-frame"),
            description="Preview Previous Frame button",
        )

    def click_next_frame(self) -> None:
        self._click_widget(
            self._button("movix-preview-next-frame"),
            description="Preview Next Frame button",
        )

    def click_retry(self) -> None:
        self._click_widget(
            self._button("movix-preview-retry"),
            description="Preview Retry button",
        )

    def seek_via_slider_key(self, key: Any) -> None:
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSlider

        slider = self.find_child(QSlider, "movix-preview-playhead")
        self._reveal_monitor()
        if not slider.isVisible() or not slider.isEnabled():
            raise AssertionError("Preview playhead slider is not interactive")
        slider.setFocus()
        QTest.keyClick(slider, key)
        self.process_events()

    def seek_to_time(self, target: Any) -> None:
        """Seek playhead to target time via the semantic playhead slider."""
        from fractions import Fraction

        slider = self._playhead_slider()
        if slider is None:
            raise AssertionError("Preview playhead slider is not interactive")
        if self.root._duration.to_fraction() <= 0:
            return
        self.press_playhead()
        self.move_playhead_to(target)
        self.release_playhead()

        # A narrow player can map several edit frames to a single pixel.
        # Complete the exact intent with the slider's real keyboard step.
        edit_rate = self.root._edit_rate
        if edit_rate is None:
            raise AssertionError("Preview panel has no edit rate")
        rate_frac = Fraction(edit_rate.numerator, edit_rate.denominator)
        target_frame = round(float(target.to_fraction() * rate_frac))
        self._complete_playhead_frame(slider, target_frame)

    def press_playhead(self) -> None:
        """Press the real playhead handle: the start of one scrub gesture.

        Hold (:meth:`move_playhead_to`) and release (:meth:`release_playhead`)
        let a test observe what the monitor shows *while* a continuous drag is
        in progress instead of only after the release.
        """
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        slider = self._playhead_slider()
        if slider is None:
            raise AssertionError("Preview playhead is not interactive")
        handle, _groove = self._playhead_geometry(slider)
        self._playhead_pointer = handle.center()
        QTest.mousePress(
            slider,
            Qt.MouseButton.LeftButton,
            pos=self._playhead_pointer,
        )
        self.process_events()

    def move_playhead_to(self, target: Any) -> None:
        """Move the held playhead pointer to one exact Program time."""
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        slider = self._playhead_slider()
        if slider is None:
            raise AssertionError("Preview playhead is not interactive")
        if self._playhead_pointer is None:
            raise AssertionError("Preview playhead has no active press")
        handle, groove = self._playhead_geometry(slider)
        self._playhead_pointer = QPoint(
            self._playhead_target_x(slider, groove, handle, target),
            handle.center().y(),
        )
        QTest.mouseMove(slider, self._playhead_pointer)
        self.process_events()

    def release_playhead(self) -> None:
        """Release the held playhead pointer at its current position."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        slider = self._playhead_slider()
        if slider is None:
            raise AssertionError("Preview playhead is not interactive")
        pointer = self._playhead_pointer
        if pointer is None:
            raise AssertionError("Preview playhead has no active press")
        QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=pointer)
        self._playhead_pointer = None
        self.process_events()

    def _playhead_slider(self) -> Any:
        """Return the interactive semantic playhead slider, or ``None``."""

        from PySide6.QtWidgets import QSlider

        slider = self.find_child(QSlider, "movix-preview-playhead")
        self._reveal_monitor()
        if not slider.isVisible() or not slider.isEnabled():
            return None
        return slider

    @staticmethod
    def _playhead_geometry(slider: Any) -> tuple[Any, Any]:
        from PySide6.QtWidgets import QStyle, QStyleOptionSlider

        option = QStyleOptionSlider()
        slider.initStyleOption(option)
        handle = slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderHandle,
            slider,
        )
        groove = slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderGroove,
            slider,
        )
        if handle.isNull() or groove.isNull():
            raise AssertionError("Preview playhead has no slider geometry")
        return handle, groove

    def _playhead_target_x(
        self,
        slider: Any,
        groove: Any,
        handle: Any,
        target: Any,
    ) -> int:
        """The groove x that maps to the exact edit frame of ``target``."""
        from fractions import Fraction

        edit_rate = self.root._edit_rate
        if edit_rate is None:
            raise AssertionError("Preview panel has no edit rate")
        duration = self.root._duration
        rate_frac = Fraction(edit_rate.numerator, edit_rate.denominator)
        target_frame = round(float(target.to_fraction() * rate_frac))
        span = groove.width() - handle.width()
        for x in range(groove.left(), groove.right() + 1):
            offset = x - groove.left() - handle.width() // 2
            value = slider.style().sliderValueFromPosition(
                slider.minimum(), slider.maximum(), offset, span
            )
            if value == target_frame:
                return x
        if duration.to_fraction() <= 0:
            return handle.center().x()
        fraction = min(
            1.0,
            max(0.0, float(target.to_fraction() / duration.to_fraction())),
        )
        return groove.left() + handle.width() // 2 + round(span * fraction)

    def _complete_playhead_frame(self, slider: Any, target_frame: int) -> None:
        """Step the real slider to the exact frame a narrow player cannot map."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        target_frame = max(
            slider.minimum(), min(slider.maximum(), target_frame)
        )
        remaining = target_frame - slider.value()
        if not remaining:
            return
        if slider.singleStep() != 1:
            raise AssertionError("Preview slider must step one edit frame")
        slider.setFocus(Qt.FocusReason.OtherFocusReason)
        key = Qt.Key.Key_Right if remaining > 0 else Qt.Key.Key_Left
        for _ in range(abs(remaining)):
            QTest.keyClick(slider, key)
        self.process_events()

    def timecode_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-preview-timecode")
        return label.text()

    def timecode_field(self) -> Any:
        """The real Program position input control."""

        from PySide6.QtWidgets import QLineEdit

        field = self.find_child(QLineEdit, "movix-preview-timecode-input")
        if not field.isEnabled():
            raise AssertionError("the Program position input is disabled")
        return field

    def timecode_field_text(self) -> str:
        """What the user has typed and not committed yet."""

        return self.timecode_field().text()

    def focus_timecode_field(self) -> None:
        from PySide6.QtCore import Qt

        field = self.timecode_field()
        self._reveal_monitor()
        field.setFocus(Qt.FocusReason.OtherFocusReason)
        self.process_events()

    def type_timecode(self, text: str) -> None:
        """Type into the position input without committing it."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        field = self.timecode_field()
        self.focus_timecode_field()
        QTest.keyClick(field, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(field, text)
        self.process_events()

    def press_in_timecode_field(self, key: Any, modifier: Any = None) -> None:
        """Press one real key while the position input owns the keyboard."""

        from PySide6.QtTest import QTest

        field = self.timecode_field()
        self.focus_timecode_field()
        if modifier is None:
            QTest.keyClick(field, key)
        else:
            QTest.keyClick(field, key, modifier)
        self.process_events()

    def submit_timecode(self) -> None:
        """Commit the typed label through the field's own Enter path."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        field = self.timecode_field()
        self.focus_timecode_field()
        QTest.keyClick(field, Qt.Key.Key_Return)
        self.process_events()

    def timecode_feedback_text(self) -> str:
        """The visible reason of the last submitted position label."""

        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-preview-timecode-feedback")
        return label.text() if label.isVisible() else ""

    def program_duration(self) -> Any:
        """The Program length the transport projects, as an exact ``Time``."""

        return self.root._duration

    def wait_for_transport(self, *, timeout_ms: int = 30_000) -> None:
        """Wait for the Program transport to be configured by its owner."""

        self.wait_for(
            lambda: self.root._edit_rate is not None,
            description="Program transport to be configured",
            observe=self.timecode_text,
            timeout_ms=timeout_ms,
        )

    def stage_text(self) -> str:
        return self.root.preview_text

    def status_badge_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-preview-stage-status")
        return label.text() if label.isVisible() else ""

    def stage_state(self) -> str:
        """The locale-independent stage key the status badge publishes."""

        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-preview-stage-status")
        return str(label.property("movixPreviewState") or "")

    @property
    def prev_frame_enabled(self) -> bool:
        return self.root.prev_frame_enabled

    @property
    def next_frame_enabled(self) -> bool:
        return self.root.next_frame_enabled

    def has_preview_image(self) -> bool:
        return self.root.has_preview_image

    def use_canonical_preview_raster(
        self,
        size: tuple[int, int] = (1_920, 1_080),
    ) -> None:
        """Pin the full preview raster for canonical Program pixel assertions.

        This is test *setup* of one monitor preference for tests that assert the
        exact Program raster (the same pixels Export consumes): the automatic
        default follows the physical pixels of whatever monitor the suite runs
        on.  The selector's own user path (combo keyboard interaction) is
        covered by ``tests/ui/test_qt_preview_quality_semantic.py``; here the
        documented ``QComboBox`` selection API is used so this unrelated setup
        never moves keyboard focus away from the widget under test.
        """

        from PySide6.QtWidgets import QComboBox

        combo = self.find_child(QComboBox, "movix-preview-quality")
        index = next(
            (
                position
                for position in range(combo.count())
                if str(combo.itemData(position)) == "full"
            ),
            -1,
        )
        if index < 0:
            raise AssertionError("preview quality combo has no full tier")
        if combo.currentIndex() != index:
            combo.setCurrentIndex(index)
        self.process_events()
        if self.preview_quality() != "full":
            raise AssertionError("the full preview quality was not applied")
        if not self.has_preview_image():
            # A gap/loading demand has no picture to upgrade; the test's own
            # acceptance wait asserts the canonical raster once it exists.
            return
        self.wait_for(
            lambda: self.displayed_frame_size() == size,
            description=f"canonical {size[0]}x{size[1]} preview raster",
            observe=self.displayed_frame_size,
            timeout_ms=20_000,
        )

    def preview_quality(self) -> str:
        """Return the preview quality choice the monitor combo shows."""

        from PySide6.QtWidgets import QComboBox

        combo = self.find_child(QComboBox, "movix-preview-quality")
        return str(combo.currentData())

    def preview_quality_status_text(self) -> str:
        """Return the current-resolution feedback next to the quality combo."""

        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-preview-quality-status")
        return label.text()

    def preview_quality_choices(self) -> tuple[str, ...]:
        from PySide6.QtWidgets import QComboBox

        combo = self.find_child(QComboBox, "movix-preview-quality")
        return tuple(str(combo.itemData(index)) for index in range(combo.count()))

    def select_preview_quality(self, value: str) -> None:
        """Select one preview quality through the real combo box."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self.find_child(QComboBox, "movix-preview-quality")
        self._reveal_monitor()
        index = next(
            (
                position
                for position in range(combo.count())
                if str(combo.itemData(position)) == value
            ),
            -1,
        )
        if index < 0:
            raise AssertionError(f"preview quality {value!r} is not listed")
        self._scroll_to_widget(combo, description="preview quality combo")
        if not combo.isVisible() or not combo.isEnabled():
            raise AssertionError("preview quality combo is not interactive")
        # The closed, non-editable combo is driven by keyboard focus only: this
        # is the real user path and it never leaves a popup grab behind.
        combo.setFocus(Qt.FocusReason.OtherFocusReason)
        self.process_events()
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        self.process_events()
        if combo.currentIndex() != index:
            raise AssertionError(
                f"preview quality {value!r} was not applied by the combo"
            )

    def displayed_frame_size(self) -> tuple[int, int] | None:
        """Return the accepted Program frame size shown by the panel, if any."""

        frame = self.root.qt_av_frame
        if frame is None:
            return None
        return (frame.image.width(), frame.image.height())

    def displayed_pixel_rgb(self, x: int, y: int) -> tuple[int, int, int] | None:
        """Return one RGB pixel of the accepted Program frame, if any."""

        frame = self.root.qt_av_frame
        if frame is None:
            return None
        color = frame.image.pixelColor(x, y)
        return (color.red(), color.green(), color.blue())

    def position(self) -> Any:
        state = self.root.av_state
        return state.position if state is not None else None

    def is_playing(self) -> bool:
        state = self.root.av_state
        return state.requested_playing if state is not None else False

    def stage_status_text(self) -> str:
        """The real Program Monitor stage badge text."""

        from PySide6.QtWidgets import QLabel

        label = self.root.findChild(QLabel, "movix-preview-stage-status")
        if label is None:
            raise AssertionError("Preview has no stage status badge")
        return label.text()

    def wait_for_position(self, target: Any, *, timeout_ms: int = 5_000) -> None:
        self.wait_for(
            lambda: self.position() == target,
            description=f"Preview position to reach {target!r}",
            observe=lambda: self.position(),
            timeout_ms=timeout_ms,
        )

    def wait_for_playing(self, is_playing: bool, *, timeout_ms: int = 5_000) -> None:
        self.wait_for(
            lambda: self.is_playing() == is_playing,
            description=f"Preview is_playing to be {is_playing!r}",
            observe=lambda: self.is_playing(),
            timeout_ms=timeout_ms,
        )

    def wait_for_generation(
        self, target_generation: int, *, timeout_ms: int = 5_000
    ) -> None:
        self.wait_for(
            lambda: (
                self.root.av_state is not None
                and self.root.av_state.generation >= target_generation
            ),
            description=f"Preview generation to reach at least {target_generation}",
            observe=lambda: (
                self.root.av_state.generation
                if self.root.av_state is not None
                else None
            ),
            timeout_ms=timeout_ms,
        )

    def _slider_geometry(self, slider: Any) -> tuple[Any, Any, int]:
        from PySide6.QtWidgets import QStyle, QStyleOptionSlider

        option = QStyleOptionSlider()
        slider.initStyleOption(option)
        handle = slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderHandle,
            slider,
        )
        groove = slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderGroove,
            slider,
        )
        if handle.isNull() or groove.isNull():
            raise AssertionError("Preview playhead has no slider geometry")
        available = max(0, groove.width() - handle.width())
        return handle, groove, available

    def press_playhead_slider(self, fraction: float | None = None) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSlider

        slider = self.find_child(QSlider, "movix-preview-playhead")
        self._reveal_monitor()
        if not slider.isVisible() or not slider.isEnabled():
            raise AssertionError("Preview playhead slider is not interactive")
        handle, groove, available = self._slider_geometry(slider)
        start = handle.center()
        if fraction is not None:
            target_x = groove.left() + handle.width() // 2 + round(
                available * fraction
            )
            start = QPoint(
                max(0, min(slider.width() - 1, target_x)),
                start.y(),
            )
        QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=start)
        self.process_events()

    def move_playhead_slider(self, fraction: float) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSlider

        if not 0 <= fraction <= 1:
            raise ValueError("playhead fraction must be between 0 and 1")
        slider = self.find_child(QSlider, "movix-preview-playhead")
        handle, groove, available = self._slider_geometry(slider)
        target_x = groove.left() + handle.width() // 2 + round(
            available * fraction
        )
        target = QPoint(
            max(0, min(slider.width() - 1, target_x)),
            handle.center().y(),
        )
        QTest.mouseMove(slider, target)
        self.process_events()

    def release_playhead_slider(self, fraction: float | None = None) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSlider

        slider = self.find_child(QSlider, "movix-preview-playhead")
        handle, groove, available = self._slider_geometry(slider)
        pos = handle.center()
        if fraction is not None:
            target_x = groove.left() + handle.width() // 2 + round(
                available * fraction
            )
            pos = QPoint(max(0, min(slider.width() - 1, target_x)), pos.y())
        QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=pos)
        self.process_events()

    def drag_playhead_fraction(self, fraction: float) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSlider, QStyle, QStyleOptionSlider

        if not 0 <= fraction <= 1:
            raise ValueError("playhead fraction must be between 0 and 1")
        slider = self.root.findChild(QSlider, "movix-preview-playhead")
        if slider is None:
            raise AssertionError("Preview has no playhead slider")
        self._reveal_monitor()
        if not slider.isVisible() or not slider.isEnabled():
            raise AssertionError("Preview playhead slider is not interactive")
        option = QStyleOptionSlider()
        slider.initStyleOption(option)
        handle = slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderHandle,
            slider,
        )
        groove = slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderGroove,
            slider,
        )
        if handle.isNull() or groove.isNull():
            raise AssertionError("Preview playhead has no slider geometry")
        start = handle.center()
        available = max(0, groove.width() - handle.width())
        target_x = groove.left() + handle.width() // 2 + round(
            available * fraction
        )
        target = QPoint(
            max(0, min(slider.width() - 1, target_x)),
            start.y(),
        )
        QTest.mousePress(
            slider,
            Qt.MouseButton.LeftButton,
            pos=start,
        )
        QTest.mouseMove(slider, target)
        QTest.mouseRelease(
            slider,
            Qt.MouseButton.LeftButton,
            pos=target,
        )
        self.process_events()

    def click_record_in(self) -> None:
        self._click_widget(
            self._button("movix-preview-mark-in"),
            description="Program Record In button",
        )

    def click_record_out(self) -> None:
        self._click_widget(
            self._button("movix-preview-mark-out"),
            description="Program Record Out button",
        )

    def click_clear_record_range(self) -> None:
        button = self._button("movix-preview-clear-record")
        if not button.isEnabled():
            raise AssertionError("Clear Record is disabled")
        self._click_widget(button, description="Program Clear Record button")

    def record_range_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-preview-record-range")
        return label.text()

    def record_in_enabled(self) -> bool:
        return self._button("movix-preview-mark-in").isEnabled()

    def record_out_enabled(self) -> bool:
        return self._button("movix-preview-mark-out").isEnabled()

    def clear_record_enabled(self) -> bool:
        return self._button("movix-preview-clear-record").isEnabled()

    def record_range_state(self) -> tuple[Any, Any]:
        """Read the session record marks from the panel projection."""
        marks = getattr(self.root, "record_range_marks", None)
        if marks is None:
            raise AssertionError("Program monitor exposes no record range marks")
        return marks()

    # --- Composition frame / settings editor (Contract §9) -----------------

    def composition_projection(self) -> Any | None:
        return self.root.clip_compositing_projection()

    def composition_frame_points(self) -> tuple[tuple[float, float], ...]:
        return self.root.composition_frame_points()

    def composition_frame_visible(self) -> bool:
        return bool(self.root.composition_frame_points())

    def is_dragging_composition(self) -> bool:
        return self.root.is_dragging_composition()

    def canvas_snap_edges(self) -> tuple[str, ...]:
        """The Program canvas edges the live drag is snapped to, if any."""

        return tuple(edge.value for edge in self.root.canvas_snap_edges())

    def canvas_snap_guide_lines(
        self,
    ) -> tuple[tuple[tuple[float, float], tuple[float, float]], ...]:
        """The live snap guides as widget-space line segments."""

        return self.root.canvas_snap_guide_lines()

    def monitor_zoom(self) -> float:
        return self.root.monitor_zoom()

    def _composition_label(self) -> Any:
        return self.root.preview_canvas_label()

    def _composition_center(self) -> tuple[float, float]:
        points = self.composition_frame_points()
        if not points:
            raise AssertionError("composition frame is not visible")
        return (
            sum(point[0] for point in points) / len(points),
            sum(point[1] for point in points) / len(points),
        )

    def press_composition_center(self) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        label = self._composition_label()
        if not label.isVisible():
            raise AssertionError("composition overlay is not visible")
        center = self._composition_center()
        point = QPoint(int(round(center[0])), int(round(center[1])))
        QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=point)
        self.process_events()

    def move_composition_by(self, dx: int, dy: int) -> None:
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        label = self._composition_label()
        center = self._composition_center()
        point = QPoint(
            int(round(center[0])) + int(dx),
            int(round(center[1])) + int(dy),
        )
        QTest.mouseMove(label, point)
        self.process_events()

    def release_composition(self, dx: int = 0, dy: int = 0) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        label = self._composition_label()
        center = self._composition_center()
        point = QPoint(
            int(round(center[0])) + int(dx),
            int(round(center[1])) + int(dy),
        )
        QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=point)
        self.process_events()

    def drag_composition_body(self, dx: int, dy: int) -> None:
        self.press_composition_center()
        self.move_composition_by(dx, dy)
        self.release_composition(dx, dy)

    def drag_composition_corner(self, index: int, factor: float) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        label = self._composition_label()
        points = self.composition_frame_points()
        if not points or index >= len(points):
            raise AssertionError("composition frame has no corner handle")
        center = self._composition_center()
        corner = points[index]
        target = (
            center[0] + (corner[0] - center[0]) * factor,
            center[1] + (corner[1] - center[1]) * factor,
        )
        start = QPoint(int(round(corner[0])), int(round(corner[1])))
        end = QPoint(int(round(target[0])), int(round(target[1])))
        QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=start)
        self.process_events()
        QTest.mouseMove(label, end)
        self.process_events()
        QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=end)
        self.process_events()

    def escape_composition_drag(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        label = self._composition_label()
        QTest.keyClick(label, Qt.Key.Key_Escape)
        self.process_events()

    # --- Canvas multi-selection (FXK-UC-003) ------------------------------

    def canvas_selection_projection(self) -> Any | None:
        return self.root.canvas_selection_projection()

    def canvas_rect(self) -> Any:
        """Return the fitted Program canvas rectangle in widget coordinates."""

        self._reveal_monitor()
        return self.root.preview_canvas_label().canvas_rect()

    def canvas_object_points(
        self, clip_id: str
    ) -> tuple[tuple[float, float], ...]:
        self._canvas_label()
        return self.root.canvas_object_points(clip_id)

    def canvas_object_center(self, clip_id: str) -> tuple[float, float]:
        points = self.canvas_object_points(clip_id)
        if not points:
            raise AssertionError(f"canvas has no visible object {clip_id!r}")
        return (
            sum(point[0] for point in points) / len(points),
            sum(point[1] for point in points) / len(points),
        )

    def canvas_selection_frame_points(
        self,
    ) -> tuple[tuple[float, float], ...]:
        self._canvas_label()
        return self.root.canvas_selection_frame_points()

    def canvas_selection_handle_point(
        self, name: str
    ) -> tuple[float, float]:
        self._canvas_label()
        for handle, x, y in self.root.canvas_selection_handle_points():
            if handle == name:
                return x, y
        raise AssertionError(f"canvas selection has no {name!r} handle")

    def canvas_hover_clip_id(self) -> str | None:
        return self.root.canvas_hover_clip_id()

    def is_dragging_canvas_selection(self) -> bool:
        return self.root.is_dragging_canvas_selection()

    def canvas_marquee_points(self) -> tuple[tuple[float, float], ...]:
        return self.root.canvas_marquee_points()

    def canvas_selection_draft(self) -> Any | None:
        return self.root.canvas_selection_draft()

    def _canvas_label(self) -> Any:
        self._reveal_monitor()
        self.process_events()
        label = self._composition_label()
        if not label.isVisible():
            raise AssertionError("Program canvas is not visible")
        return label

    def press_canvas_point(
        self, x: float, y: float, *, shift: bool = False
    ) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        label = self._canvas_label()
        modifier = (
            Qt.KeyboardModifier.ShiftModifier
            if shift
            else Qt.KeyboardModifier.NoModifier
        )
        QTest.mousePress(
            label,
            Qt.MouseButton.LeftButton,
            modifier,
            QPoint(int(round(x)), int(round(y))),
        )
        self.process_events()

    def move_canvas_pointer(
        self, x: float, y: float, *, shift: bool = False
    ) -> None:
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        del shift
        label = self._canvas_label()
        QTest.mouseMove(label, QPoint(int(round(x)), int(round(y))), 0)
        self.process_events()

    def release_canvas_pointer(
        self, x: float, y: float, *, shift: bool = False
    ) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        label = self._canvas_label()
        modifier = (
            Qt.KeyboardModifier.ShiftModifier
            if shift
            else Qt.KeyboardModifier.NoModifier
        )
        QTest.mouseRelease(
            label,
            Qt.MouseButton.LeftButton,
            modifier,
            QPoint(int(round(x)), int(round(y))),
        )
        self.process_events()

    def click_canvas_point(
        self, x: float, y: float, *, shift: bool = False
    ) -> None:
        self.press_canvas_point(x, y, shift=shift)
        self.release_canvas_pointer(x, y, shift=shift)

    def click_canvas_object(
        self, clip_id: str, *, shift: bool = False
    ) -> None:
        x, y = self.canvas_object_center(clip_id)
        self.click_canvas_point(x, y, shift=shift)

    def drag_canvas_object(
        self, clip_id: str, dx: int, dy: int
    ) -> None:
        x, y = self.canvas_object_center(clip_id)
        self.press_canvas_point(x, y)
        self.move_canvas_pointer(x + dx, y + dy)
        self.release_canvas_pointer(x + dx, y + dy)

    def drag_canvas_marquee(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        *,
        shift: bool = False,
    ) -> None:
        self.press_canvas_point(start[0], start[1], shift=shift)
        self.move_canvas_pointer(end[0], end[1], shift=shift)
        self.release_canvas_pointer(end[0], end[1], shift=shift)

    def drag_canvas_handle(
        self, name: str, *, factor: float = 2.0, angle_degrees: float = 0.0
    ) -> None:
        """Drag one shared-boundary handle with real pointer events."""

        import math

        x, y = self.canvas_selection_handle_point(name)
        frame = self.canvas_selection_frame_points()
        if not frame:
            raise AssertionError("canvas selection has no shared boundary")
        pivot_x = sum(point[0] for point in frame) / len(frame)
        pivot_y = sum(point[1] for point in frame) / len(frame)
        if angle_degrees:
            radians = math.radians(angle_degrees)
            dx = x - pivot_x
            dy = y - pivot_y
            target_x = pivot_x + dx * math.cos(radians) - dy * math.sin(
                radians
            )
            target_y = pivot_y + dx * math.sin(radians) + dy * math.cos(
                radians
            )
        else:
            target_x = pivot_x + (x - pivot_x) * factor
            target_y = pivot_y + (y - pivot_y) * factor
        self.press_canvas_point(x, y)
        self.move_canvas_pointer(target_x, target_y)
        self.release_canvas_pointer(target_x, target_y)

    def escape_canvas_gesture(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        label = self._canvas_label()
        QTest.keyClick(label, Qt.Key.Key_Escape)
        self.process_events()

    def crop_mode_active(self) -> bool:
        return self.root.crop_mode_active()

    def crop_drag_enabled(self) -> bool:
        return self.root.crop_drag_enabled()

    def crop_frame_points(self) -> tuple[tuple[float, float], ...]:
        return self.root.crop_frame_points()

    def crop_handle_points(self) -> tuple[tuple[str, float, float], ...]:
        return self.root.crop_handle_points()

    def crop_handle_point(self, name: str) -> tuple[float, float]:
        for handle, x, y in self.crop_handle_points():
            if handle == name:
                return x, y
        raise AssertionError(f"crop mode has no {name!r} handle")

    def is_dragging_crop(self) -> bool:
        return self.root.is_dragging_crop()

    def crop_draft_params(self) -> Any | None:
        return self._composition_label().crop_draft_params()

    def crop_feedback_text(self) -> str:
        return self.root.effects_panel().crop_feedback_text()

    def press_crop_handle(self, name: str) -> QPoint:
        """Press one real Crop handle without moving the pointer yet."""

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        label = self._composition_label()
        x, y = self.crop_handle_point(name)
        point = QPoint(int(round(x)), int(round(y)))
        QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=point)
        self.process_events()
        return point

    def move_crop_handle_to(self, x: float, y: float) -> None:
        """Move the pressed Crop handle to one canvas widget position."""

        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        label = self._composition_label()
        QTest.mouseMove(label, QPoint(int(round(x)), int(round(y))))
        self.process_events()

    def release_crop_handle(self, x: float, y: float) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        label = self._composition_label()
        QTest.mouseRelease(
            label,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(round(x)), int(round(y))),
        )
        self.process_events()

    def drag_crop_handle_to(self, name: str, x: float, y: float) -> None:
        """Drag one Crop handle to a canvas widget position with real events."""

        self.press_crop_handle(name)
        self.move_crop_handle_to(x, y)
        self.release_crop_handle(x, y)

    def escape_crop_drag(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(self._composition_label(), Qt.Key.Key_Escape)
        self.process_events()

    def focus_composition(self) -> None:
        """Focus the Program canvas the way a user click does, without a drag."""

        self.drag_composition_body(0, 0)

    def press_arrow(
        self, key: str, *, shift: bool = False, repeats: int = 1,
    ) -> None:
        """Send real arrow keys to the focused Program canvas."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        arrow = {
            "left": Qt.Key.Key_Left,
            "right": Qt.Key.Key_Right,
            "up": Qt.Key.Key_Up,
            "down": Qt.Key.Key_Down,
        }[key]
        modifier = (
            Qt.KeyboardModifier.ShiftModifier
            if shift else Qt.KeyboardModifier.NoModifier
        )
        label = self._composition_label()
        for _ in range(repeats):
            QTest.keyClick(label, arrow, modifier)
        self.process_events()

    def is_nudging(self) -> bool:
        """True while an arrow-key draft is still waiting for its commit."""

        return bool(self._composition_label().is_nudging())

    def _inspector_child(self, object_type: Any, object_name: str) -> Any:
        """Locate the monitor-owned editors in their actual Inspector host."""
        for panel in (
            self.root.compositing_panel(), self.root.keyframe_panel(),
            self.root.animation_preset_panel(),
            self.root.effects_panel(), self.root.color_panel(),
            self.root.lut_panel(),
        ):
            widget = panel.findChild(object_type, object_name)
            if widget is not None:
                return widget
        return None

    def reset_compositing(
        self, *, opacity: bool = False, blend: bool = False
    ) -> None:
        """Reset one static compositing family through its visible button."""
        from PySide6.QtWidgets import QPushButton

        if blend:
            name = "movix-preview-reset-blend-mode"
        elif opacity:
            name = "movix-preview-reset-opacity"
        else:
            name = "movix-preview-reset-transform"
        button = self._inspector_child(QPushButton, name)
        if button is None:
            raise AssertionError(f"missing composition reset button: {name}")
        self._click_widget(button, description=name)

    def _frame_size_button(self, mode: Any) -> Any:
        from PySide6.QtWidgets import QPushButton

        from movix.app import ClipFitMode

        if not isinstance(mode, ClipFitMode):
            raise TypeError("frame size mode must be a ClipFitMode")
        name = f"movix-preview-frame-size-{mode.value}"
        button = self._inspector_child(QPushButton, name)
        if button is None:
            raise AssertionError(f"missing frame size button: {name}")
        return button

    def frame_size_enabled(self, mode: Any) -> bool:
        """True when the real Inspector frame-size entry accepts a click."""

        return bool(self._frame_size_button(mode).isEnabled())

    def click_frame_size(self, mode: Any) -> None:
        """Click one real Inspector frame-size entry (Fit or Fill)."""

        button = self._frame_size_button(mode)
        if not button.isEnabled():
            raise AssertionError(f"frame size entry is disabled: {mode}")
        self._click_widget(button, description=button.objectName())
        self.process_events()

    def compositing_panel(self) -> Any:
        """Return the real Inspector Transform/Opacity panel widget."""

        return self.root.compositing_panel()

    def compositing_scale_text(self) -> str:
        """Return the projected Scale value of the real Inspector field."""

        return self.compositing_field_text("movix-preview-transform-scale")

    def compositing_field(self, object_name: str) -> Any:
        """Return one visible Inspector numeric editor by object name."""
        from PySide6.QtWidgets import QLineEdit

        editor = self._inspector_child(QLineEdit, object_name)
        if editor is None:
            raise AssertionError(
                f"composition editor has no field {object_name!r}"
            )
        return editor

    def set_compositing_field(
        self, object_name: str, text: str, *, commit: bool = True
    ) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit

        editor = self._inspector_child(QLineEdit, object_name)
        if editor is None:
            raise AssertionError(
                f"composition editor has no field {object_name!r}"
            )
        if not editor.isEnabled():
            raise AssertionError(f"composition field {object_name!r} is disabled")
        self._click_widget(editor, description=object_name)
        QTest.keyClick(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(editor, text)
        if commit:
            QTest.keyClick(editor, Qt.Key.Key_Return)
        self.process_events()

    def keyframe_dot(self, parameter: str) -> Any:
        """Return the inline keyframe entry of one animatable parameter."""
        from PySide6.QtWidgets import QToolButton

        name = f"movix-preview-keyframe-dot-{parameter}"
        widget = self._inspector_child(QToolButton, name)
        if widget is None:
            raise AssertionError(f"Inspector has no keyframe entry {name!r}")
        return widget

    def keyframe_dot_state(self, parameter: str) -> str:
        """Return the entry's projected state token (none/animated/on_keyframe)."""
        return str(self.keyframe_dot(parameter).property("movixKeyframeState"))

    def keyframe_dot_enabled(self, parameter: str) -> bool:
        return bool(self.keyframe_dot(parameter).isEnabled())

    def click_keyframe_dot(self, parameter: str) -> None:
        """Activate one keyframe entry exactly like a user click."""
        self._click_widget(
            self.keyframe_dot(parameter),
            description=f"keyframe entry {parameter}",
        )

    def open_keyframe_dot_menu(self, parameter: str) -> None:
        """Open the entry's context menu through a real context-menu event."""
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtGui import QContextMenuEvent

        dot = self.keyframe_dot(parameter)
        center = dot.rect().center()
        event = QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, center, dot.mapToGlobal(center)
        )
        QCoreApplication.sendEvent(dot, event)
        self.process_events()

    def keyframe_dot_menu(self, parameter: str) -> Any:
        """Return the entry's open context menu widget."""
        dot = self.keyframe_dot(parameter)
        return getattr(dot, "_keyframe_menu", None)

    def align_button(self, alignment: str) -> Any:
        """Return one of the six single-object canvas align buttons."""
        from PySide6.QtWidgets import QPushButton

        name = f"movix-preview-align-{alignment}"
        widget = self._inspector_child(QPushButton, name)
        if widget is None:
            raise AssertionError(f"Inspector has no align button {name!r}")
        return widget

    def align_enabled(self, alignment: str) -> bool:
        return bool(self.align_button(alignment).isEnabled())

    def click_align(self, alignment: str) -> None:
        """Activate one canvas alignment exactly like a user click."""
        self._click_widget(
            self.align_button(alignment),
            description=f"align {alignment}",
        )

    def animation_preset_panel(self) -> Any:
        return self.root.animation_preset_panel()

    def animation_preset_names(self) -> list[str]:
        from PySide6.QtWidgets import QComboBox

        combo = self._inspector_child(
            QComboBox, "movix-preview-animation-preset"
        )
        if combo is None:
            raise AssertionError("Inspector has no animation preset combo")
        return [combo.itemText(index) for index in range(combo.count())]

    def select_animation_preset(self, token: str) -> None:
        """Choose one animation preset by its stable token."""
        from PySide6.QtWidgets import QComboBox

        combo = self._inspector_child(
            QComboBox, "movix-preview-animation-preset"
        )
        if combo is None:
            raise AssertionError("Inspector has no animation preset combo")
        index = next(
            (
                position
                for position in range(combo.count())
                if combo.itemData(position) == token
            ),
            None,
        )
        if index is None:
            raise AssertionError(f"animation preset {token!r} is not offered")
        if not combo.isEnabled():
            raise AssertionError("the animation preset combo is disabled")
        self._click_widget(combo, description="animation preset combo")
        combo.setCurrentIndex(index)
        self.process_events()

    def set_animation_duration(self, frames: int) -> None:
        """Set the preset duration in whole Sequence frames."""
        from PySide6.QtWidgets import QSpinBox

        spin = self._inspector_child(
            QSpinBox, "movix-preview-animation-duration"
        )
        if spin is None:
            raise AssertionError("Inspector has no animation duration field")
        if not spin.isEnabled():
            raise AssertionError("the animation duration field is disabled")
        spin.setFocus()
        spin.selectAll()
        spin.setValue(int(frames))
        self.process_events()

    def animation_duration_limits(self) -> tuple[int, int]:
        from PySide6.QtWidgets import QSpinBox

        spin = self._inspector_child(
            QSpinBox, "movix-preview-animation-duration"
        )
        if spin is None:
            raise AssertionError("Inspector has no animation duration field")
        return int(spin.minimum()), int(spin.maximum())

    def click_animation_apply(self) -> None:
        """Apply the chosen preset through its visible button."""
        from PySide6.QtWidgets import QPushButton

        button = self._inspector_child(
            QPushButton, "movix-preview-animation-apply"
        )
        if button is None:
            raise AssertionError("Inspector has no animation apply button")
        self._click_widget(button, description="apply animation preset")

    def animation_feedback(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self._inspector_child(
            QLabel, "movix-preview-animation-feedback"
        )
        if label is None:
            return ""
        return label.text() if label.isVisible() else ""

    def open_canvas_context_menu(self) -> None:
        """Open the Program canvas context menu through a real event."""
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtGui import QContextMenuEvent

        canvas = self._composition_label()
        center = canvas.rect().center()
        event = QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, center, canvas.mapToGlobal(center)
        )
        QCoreApplication.sendEvent(canvas, event)
        self.process_events()

    def canvas_context_menu(self) -> Any:
        """Return the open canvas context menu widget, if any."""
        from PySide6.QtWidgets import QMenu

        window = self.root.window()
        menu = window.findChild(QMenu, "movix-canvas-context-menu")
        if menu is None or not menu.isVisible():
            return None
        return menu

    def canvas_context_entry_names(self) -> list[str]:
        from PySide6.QtWidgets import QMenu

        menu = self.canvas_context_menu()
        if not isinstance(menu, QMenu):
            raise AssertionError("no canvas context menu is open")
        return [
            action.objectName()
            for action in menu.actions()
            if action.objectName()
        ]

    def canvas_context_entry_enabled(self, object_name: str) -> bool:
        from PySide6.QtWidgets import QMenu

        menu = self.canvas_context_menu()
        if not isinstance(menu, QMenu):
            raise AssertionError("no canvas context menu is open")
        for action in menu.actions():
            if action.objectName() == object_name:
                return bool(action.isEnabled())
        raise AssertionError(f"canvas context menu has no entry {object_name!r}")

    def trigger_canvas_context_entry(self, object_name: str) -> None:
        """Activate one canvas context entry exactly like a user click."""
        from PySide6.QtWidgets import QMenu

        menu = self.canvas_context_menu()
        if not isinstance(menu, QMenu):
            raise AssertionError("no canvas context menu is open")
        for action in menu.actions():
            if action.objectName() == object_name:
                action.trigger()
                self.process_events()
                return
        raise AssertionError(f"canvas context menu has no entry {object_name!r}")

    def dismiss_canvas_context_menu(self) -> None:
        from PySide6.QtWidgets import QMenu

        menu = self.canvas_context_menu()
        if isinstance(menu, QMenu):
            menu.close()
            self.process_events()

    def canvas_has_focus(self) -> bool:
        return bool(self._composition_label().hasFocus())

    def effect_projection(self) -> Any | None:
        return self.root.clip_compositing_projection()

    def color_projection(self) -> Any | None:
        return self.root.clip_color_projection()

    def color_input_status(self) -> str:
        return self.root.color_input_status()

    def color_confirm_enabled(self) -> bool:
        return self.root.color_confirm_enabled()

    def color_field_enabled(self, object_name: str) -> bool:
        return self.root.color_field_enabled(object_name)

    def set_color_field(
        self, object_name: str, text: str, *, commit: bool = True
    ) -> None:
        self.set_compositing_field(object_name, text, commit=commit)

    def color_field_text(self, object_name: str) -> str:
        return self.compositing_field_text(object_name)

    def click_color_control(self, object_name: str) -> None:
        from PySide6.QtWidgets import QWidget

        widget = self._inspector_child(QWidget, object_name)
        if widget is None:
            raise AssertionError(f"color panel has no control {object_name!r}")
        self._click_widget(widget, description=f"color control {object_name}")

    def color_bypass_checked(self) -> bool:
        from PySide6.QtWidgets import QCheckBox

        widget = self._inspector_child(QCheckBox, "movix-color-bypass")
        if widget is None:
            raise AssertionError("color panel has no bypass checkbox")
        return widget.isChecked()

    def lut_projection(self) -> Any | None:
        return self.root.clip_lut_projection()

    def lut_library_names(self) -> tuple[str, ...]:
        return self.root.lut_panel().library_names()

    def select_lut_library_entry(self, name: str) -> None:
        """Select one browsable LUT entry through the real list control."""
        from PySide6.QtWidgets import QListWidget

        widget = self._inspector_child(QListWidget, "movix-lut-library")
        if widget is None:
            raise AssertionError("LUT panel has no library list")
        panel = self.root.lut_panel()
        if not panel.select_library_entry(name):
            raise AssertionError(f"LUT library has no entry {name!r}")
        self.process_events()

    def click_lut_control(self, object_name: str) -> None:
        from PySide6.QtWidgets import QWidget

        widget = self._inspector_child(QWidget, object_name)
        if widget is None:
            raise AssertionError(f"LUT panel has no control {object_name!r}")
        self._click_widget(widget, description=f"LUT control {object_name}")

    def set_lut_intensity(self, text: str, *, commit: bool = True) -> None:
        self.set_compositing_field("movix-lut-intensity", text, commit=commit)

    def lut_intensity_text(self) -> str:
        return self.root.lut_panel().intensity_text()

    def lut_feedback_text(self) -> str:
        return self.root.lut_panel().feedback_text()

    def lut_apply_enabled(self) -> bool:
        return self.root.lut_panel().is_apply_enabled()

    def lut_intensity_enabled(self) -> bool:
        return self.root.lut_panel().is_intensity_enabled()

    def show_scopes(self, visible: bool = True) -> None:
        toggle = self.root.scopes_toggle()
        self._reveal_inspector(toggle)
        if toggle.isChecked() != visible:
            self._click_widget(toggle, description="Program scopes toggle")
        self.process_events()

    def scopes_visible(self) -> bool:
        return self.root.scopes_visible()

    def scopes_status(self) -> str:
        return self.root.scopes_panel().status_text()

    def scopes_measurement(self) -> Any | None:
        return self.root.scopes_panel().measurement()

    def scopes_grid(self, kind: str) -> bytes | None:
        from movix.media import ProgramScopeKind

        return self.root.scopes_panel().measurement_grid(
            ProgramScopeKind(kind)
        )

    def select_scope_tab(self, index: int) -> None:
        self.root.scopes_panel().select_kind(index)
        self.process_events()



    def click_effect_control(self, object_name: str) -> None:
        from PySide6.QtWidgets import QWidget

        widget = self._inspector_child(QWidget, object_name)
        if widget is None:
            raise AssertionError(f"effect editor has no control {object_name!r}")
        self._click_widget(widget, description=f"effect control {object_name}")

    def click_effect_add(self, kind: str) -> None:
        names = {
            "crop": "movix-effect-add-crop",
            "blur": "movix-effect-add-blur",
            "sharpen": "movix-effect-add-sharpen",
            "chroma_key": "movix-effect-add-chroma_key",
        }
        self.click_effect_control(names[kind])

    def set_effect_field(
        self, object_name: str, text: str, *, commit: bool = True
    ) -> None:
        self.set_compositing_field(object_name, text, commit=commit)

    def effect_field_text(self, object_name: str) -> str:
        return self.compositing_field_text(object_name)

    def select_effect_row(self, row: int) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QListWidget

        widget = self._inspector_child(QListWidget, "movix-effects-list")
        if widget is None:
            raise AssertionError("effect editor has no stack list")
        item = widget.item(row)
        if item is None:
            raise AssertionError(f"effect stack has no row {row}")
        widget.setFocus()
        widget.scrollToItem(item)
        self.process_events()
        rect = widget.visualItemRect(item)
        QTest.mouseClick(
            widget.viewport(),
            Qt.MouseButton.LeftButton,
            pos=rect.center(),
        )
        self.process_events()

    def effect_row_count(self) -> int:
        from PySide6.QtWidgets import QListWidget

        widget = self._inspector_child(QListWidget, "movix-effects-list")
        if widget is None:
            return 0
        return widget.count()

    def mask_overlay_points(self) -> tuple[tuple[float, float], ...]:
        return self.root.mask_overlay_points()

    def compositing_field_enabled(self, object_name: str) -> bool:
        from PySide6.QtWidgets import QLineEdit

        editor = self._inspector_child(QLineEdit, object_name)
        if editor is None:
            raise AssertionError(
                f"composition editor has no field {object_name!r}"
            )
        return editor.isEnabled()

    def compositing_field_text(self, object_name: str) -> str:
        from PySide6.QtWidgets import QLineEdit

        editor = self._inspector_child(QLineEdit, object_name)
        if editor is None:
            raise AssertionError(
                f"composition editor has no field {object_name!r}"
            )
        return editor.text()

    def mirror_horizontal(self) -> bool | None:
        """Return the mirror state projected by the real Inspector checkbox."""

        from PySide6.QtWidgets import QCheckBox

        checkbox = self._inspector_child(
            QCheckBox, "movix-preview-mirror-horizontal"
        )
        if checkbox is None:
            raise AssertionError("composition editor has no mirror control")
        return checkbox.isChecked()

    def mirror_enabled(self) -> bool:
        from PySide6.QtWidgets import QCheckBox

        checkbox = self._inspector_child(
            QCheckBox, "movix-preview-mirror-horizontal"
        )
        if checkbox is None:
            raise AssertionError("composition editor has no mirror control")
        return checkbox.isEnabled()

    def mirror_feedback_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self._inspector_child(QLabel, "movix-preview-mirror-feedback")
        if label is None:
            raise AssertionError("composition editor has no mirror feedback")
        return label.text()

    def set_mirror_horizontal(self, mirrored: bool) -> None:
        """Toggle the real Inspector mirror checkbox through a click."""

        from PySide6.QtWidgets import QCheckBox

        checkbox = self._inspector_child(
            QCheckBox, "movix-preview-mirror-horizontal"
        )
        if checkbox is None:
            raise AssertionError("composition editor has no mirror control")
        if not checkbox.isEnabled():
            raise AssertionError("mirror control is disabled")
        if checkbox.isChecked() == bool(mirrored):
            return
        self._click_widget(checkbox, description="movix-preview-mirror-horizontal")
        self.process_events()

    def blend_mode(self) -> Any:
        """Return the current blend token projected by the real combo box."""

        from PySide6.QtWidgets import QComboBox

        from movix.core import ClipBlendMode

        combo = self._inspector_child(QComboBox, "movix-preview-blend-mode")
        if combo is None:
            raise AssertionError("composition editor has no blend mode control")
        value = combo.currentData()
        return ClipBlendMode(value) if isinstance(value, str) else None

    def blend_mode_enabled(self) -> bool:
        from PySide6.QtWidgets import QComboBox

        combo = self._inspector_child(QComboBox, "movix-preview-blend-mode")
        if combo is None:
            raise AssertionError("composition editor has no blend mode control")
        return combo.isEnabled()

    def blend_mode_text(self) -> str:
        from PySide6.QtWidgets import QComboBox

        combo = self._inspector_child(QComboBox, "movix-preview-blend-mode")
        if combo is None:
            raise AssertionError("composition editor has no blend mode control")
        return combo.currentText()

    def blend_feedback_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self._inspector_child(QLabel, "movix-preview-blend-feedback")
        if label is None:
            raise AssertionError("composition editor has no blend feedback")
        return label.text()

    def select_blend_mode(self, mode: Any) -> None:
        """Choose one offered blend mode through the real combo box."""

        from PySide6.QtWidgets import QComboBox

        from movix.core import ClipBlendMode

        expected = mode if isinstance(mode, ClipBlendMode) else ClipBlendMode(mode)
        combo = self._inspector_child(QComboBox, "movix-preview-blend-mode")
        if combo is None:
            raise AssertionError("composition editor has no blend mode control")
        index = next(
            (
                position
                for position in range(combo.count())
                if combo.itemData(position) == expected.value
            ),
            -1,
        )
        if index < 0:
            raise AssertionError(f"blend mode {expected!r} is not offered")
        if not combo.isEnabled():
            raise AssertionError("blend mode control is disabled")
        if combo.currentIndex() == index:
            return
        combo.setFocus()
        combo.setCurrentIndex(index)
        self.process_events()

    def set_monitor_zoom(self, value: float) -> None:
        """Type one monitor zoom into the real Program Monitor control."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QDoubleSpinBox

        spin = self._inspector_child(QDoubleSpinBox, "movix-preview-monitor-zoom")
        if spin is None:
            raise AssertionError("composition editor has no monitor zoom control")
        # The zoom control belongs to the Clip compositing editor, so it only
        # becomes interactive once the Program Monitor publishes a video Clip.
        self.wait_for(
            lambda: spin.isVisible() and spin.isEnabled(),
            description="monitor zoom control to be interactive",
        )
        spin.setFocus()
        QTest.keyClick(spin, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(spin, f"{value}")
        QTest.keyClick(spin, Qt.Key.Key_Return)
        self.process_events()
        if abs(spin.value() - float(value)) > 1e-9:
            raise AssertionError(
                f"monitor zoom did not apply {value!r}: {spin.value()!r}"
            )

    # ---- keyframe Inspector ------------------------------------------------

    def set_program_playhead(self, at: Any) -> None:
        """Move the exact Program position through the real Router path.

        The keyframe editor is bound to the tab's accepted Program position, so
        a seek must go through the same interaction update the transport uses,
        then republish the selected Clip's projection.
        """

        window = self.root.window()
        state = window.workspace.observe()
        tab = next(item for item in state.tabs if item.is_current)
        runtime = window._tabs_by_id[tab.tab_id]
        target = window._target_for_tab(tab)
        window._command_router.update_interaction(target=target, playhead=at)
        refreshed = next(
            item for item in window.workspace.observe().tabs
            if item.tab_id == tab.tab_id
        )
        window._refresh_clip_compositing_editor(runtime, refreshed)
        self.process_events()

    def program_playhead(self) -> Any:
        """Return the tab's accepted Program position from the Router."""

        window = self.root.window()
        state = window.workspace.observe()
        tab = next(item for item in state.tabs if item.is_current)
        target = window._target_for_tab(tab)
        projection = window._command_router._projection.tab_projection(target)
        return None if projection is None else projection.playhead

    def keyframe_projection(self) -> Any | None:
        return self.root.clip_keyframe_projection()

    def keyframe_panel(self) -> Any:
        return self.root.keyframe_panel()

    def select_keyframe_parameter(self, parameter: Any) -> None:
        from PySide6.QtWidgets import QComboBox

        combo = self._inspector_child(QComboBox, "movix-keyframe-parameter")
        if combo is None:
            raise AssertionError("keyframe panel has no parameter selector")
        index = next(
            (
                position
                for position in range(combo.count())
                if combo.itemData(position) == parameter
            ),
            -1,
        )
        if index < 0:
            raise AssertionError("keyframe parameter is not offered")
        self._reveal_inspector(combo)
        combo.setCurrentIndex(index)
        if combo.currentIndex() != index:  # pragma: no cover - defensive
            raise AssertionError("keyframe parameter selector did not apply")
        self.process_events()

    def keyframe_parameter_label(self) -> str:
        from PySide6.QtWidgets import QComboBox

        combo = self._inspector_child(QComboBox, "movix-keyframe-parameter")
        if combo is None:
            raise AssertionError("keyframe panel has no parameter selector")
        return combo.currentText()

    def keyframe_state_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self._inspector_child(QLabel, "movix-keyframe-state")
        if label is None:
            raise AssertionError("keyframe panel has no state label")
        return label.text()

    def keyframe_value_text(self) -> str:
        from PySide6.QtWidgets import QLineEdit

        field = self._inspector_child(QLineEdit, "movix-keyframe-value")
        if field is None:
            raise AssertionError("keyframe panel has no value field")
        return field.text()

    def set_keyframe_value(self, text: str, *, commit: bool = True) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit

        field = self._inspector_child(QLineEdit, "movix-keyframe-value")
        if field is None:
            raise AssertionError("keyframe panel has no value field")
        self._click_widget(field, description="keyframe value")
        QTest.keyClick(field, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(field, text)
        if commit:
            QTest.keyClick(field, Qt.Key.Key_Return)
        self.process_events()

    def click_keyframe_control(self, object_name: str) -> None:
        from PySide6.QtWidgets import QWidget

        widget = self._inspector_child(QWidget, object_name)
        if widget is None:
            raise AssertionError(f"keyframe panel has no control {object_name!r}")
        self._click_widget(widget, description=f"keyframe control {object_name}")

    def keyframe_control_enabled(self, object_name: str) -> bool:
        from PySide6.QtWidgets import QWidget

        widget = self._inspector_child(QWidget, object_name)
        if widget is None:
            raise AssertionError(f"keyframe panel has no control {object_name!r}")
        return widget.isEnabled()

    def set_keyframe_interpolation(self, interpolation: Any) -> None:
        from PySide6.QtWidgets import QComboBox

        combo = self._inspector_child(QComboBox, "movix-keyframe-interpolation")
        if combo is None:
            raise AssertionError("keyframe panel has no interpolation selector")
        index = next(
            (
                position
                for position in range(combo.count())
                if combo.itemData(position) == interpolation
            ),
            -1,
        )
        if index < 0:
            raise AssertionError("interpolation is not offered")
        combo.setCurrentIndex(index)
        self.process_events()

    def keyframe_interpolation(self) -> Any:
        from PySide6.QtWidgets import QComboBox

        from movix.core import KeyframeInterpolation

        combo = self._inspector_child(QComboBox, "movix-keyframe-interpolation")
        if combo is None:
            raise AssertionError("keyframe panel has no interpolation selector")
        value = combo.currentData()
        if isinstance(value, KeyframeInterpolation):
            return value
        if isinstance(value, str):
            return KeyframeInterpolation(value)
        return None

    def keyframe_feedback_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self._inspector_child(QLabel, "movix-keyframe-feedback")
        if label is None:
            raise AssertionError("keyframe panel has no feedback label")
        return label.text()

    def lane_points(self) -> tuple[Any, ...]:
        lane = self._lane_widget()
        projection = lane.projection()
        if projection is None or projection.lane is None:
            return ()
        return projection.lane.points

    def lane_selected_id(self) -> str | None:
        return self._lane_widget().selected_keyframe_id()

    def lane_positions(self) -> tuple[tuple[str, float], ...]:
        return self._lane_widget().point_positions()

    def click_lane_x(self, x: float) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        lane = self._lane_widget()
        lane.setFocus()
        QTest.mouseClick(
            lane,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(round(x)), lane.height() // 2),
        )
        self.process_events()

    def drag_lane_point(self, from_x: float, to_x: float) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        lane = self._lane_widget()
        lane.setFocus()
        start = QPoint(int(round(from_x)), lane.height() // 2)
        end = QPoint(int(round(to_x)), lane.height() // 2)
        QTest.mousePress(lane, Qt.MouseButton.LeftButton, pos=start)
        self.process_events()
        QTest.mouseMove(lane, end)
        self.process_events()
        QTest.mouseRelease(lane, Qt.MouseButton.LeftButton, pos=end)
        self.process_events()

    def press_lane_point(self, x: float) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        lane = self._lane_widget()
        lane.setFocus()
        QTest.mousePress(
            lane,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(round(x)), lane.height() // 2),
        )
        self.process_events()

    def move_lane_pointer(self, x: float) -> None:
        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        lane = self._lane_widget()
        QTest.mouseMove(
            lane, QPoint(int(round(x)), lane.height() // 2)
        )
        self.process_events()

    def release_lane_pointer(self, x: float) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        lane = self._lane_widget()
        QTest.mouseRelease(
            lane,
            Qt.MouseButton.LeftButton,
            pos=QPoint(int(round(x)), lane.height() // 2),
        )
        self.process_events()

    def escape_lane_drag(self) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        lane = self._lane_widget()
        QTest.keyClick(lane, Qt.Key.Key_Escape)
        self.process_events()

    def is_lane_visible(self) -> bool:
        return self._lane_widget().isVisible()

    def _lane_widget(self) -> Any:
        from PySide6.QtWidgets import QWidget

        window = self.root.window()
        for candidate in window.findChildren(QWidget):
            if candidate.objectName() == "movix-timeline-keyframe-lane":
                return candidate
        raise AssertionError("Workspace has no Timeline keyframe lane")


class MediaRelinkDialogDriver(QtSemanticDriver):
    """Drive the modal Media Relink review through its real buttons.

    The dialog runs in its own ``exec()`` loop, so a caller schedules drive
    steps before clicking the Media Panel entry. Every action here is a real
    ``QTest`` click on a production button: Choose Candidate… (its native file
    chooser is substituted by the caller), Confirm Relink and Cancel.
    """

    _OBJECT_NAME = "movix-media-relink-review"

    @classmethod
    def find(
        cls, application: Any | None = None
    ) -> "MediaRelinkDialogDriver | None":
        instance = _application(application)
        for widget in instance.topLevelWidgets():
            if (
                widget.objectName() == cls._OBJECT_NAME
                and widget.isVisible()
            ):
                return cls(widget, application=instance)
        return None

    def is_open(self) -> bool:
        return bool(self.root.isVisible())

    def _button(self, object_name: str) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self.find_child(
            QPushButton, object_name, semantic=object_name
        )

    def choose_button(self) -> Any:
        return self._button("movix-media-relink-choose")

    def confirm_button(self) -> Any:
        return self._button("movix-media-relink-confirm")

    def cancel_button(self) -> Any:
        return self._button("movix-media-relink-cancel")

    def confirm_enabled(self) -> bool:
        return bool(self.confirm_button().isEnabled())

    def compatibility_text(self) -> str:
        """Read the visible compatibility sentence (no action, no state write)."""

        return str(self.root._compatibility.text())

    def choose_candidate(self) -> None:
        self._click_widget(
            self.choose_button(), description="Choose Relink Candidate"
        )

    def confirm(self) -> None:
        self._click_widget(
            self.confirm_button(), description="Confirm Relink"
        )

    def cancel(self) -> None:
        self._click_widget(self.cancel_button(), description="Cancel Relink")


class MediaPanelDriver(QtSemanticDriver):
    """Drive Media Panel card intents and inspect its frozen projections."""

    def __init__(self, root: Any, *, application: Any | None = None) -> None:
        super().__init__(root, application=application)
        self._drag_card: Any = None

    def _asset_grid(self) -> Any:
        from PySide6.QtWidgets import QAbstractScrollArea

        return self.find_child(
            QAbstractScrollArea,
            "movix-media-asset-grid",
            semantic="Media Panel asset view",
        )

    def card(self, asset_id: str) -> Any:
        """Return the real card widget for one committed Asset identity."""

        card = self._asset_grid().card(asset_id)
        if card is None:
            raise AssertionError(f"Media Panel has no Asset card {asset_id!r}")
        return card

    def row(self, asset_id: str) -> Any:
        for projection in self.root.projections:
            if projection.asset_id == asset_id:
                return projection
        raise AssertionError(f"Media Panel has no Asset row {asset_id!r}")

    def card_global_center(self, asset_id: str) -> Any:
        """Return the global screen center of one Asset card's real geometry."""

        card = self.card(asset_id)
        rect = card.rect()
        if rect.isEmpty():
            raise AssertionError(f"Media Panel Asset card {asset_id!r} has no geometry")
        return card.mapToGlobal(rect.center())

    def favorite_button(self, asset_id: str) -> Any:
        """Return the real favorite toggle of one Asset card."""
        from PySide6.QtWidgets import QToolButton

        card = self.card(asset_id)
        button = card.findChild(QToolButton, "media-card-favorite")
        if button is None:
            raise AssertionError(
                f"Media Panel card {asset_id!r} has no favorite entry"
            )
        return button

    def click_favorite(self, asset_id: str) -> None:
        self._click_widget(
            self.favorite_button(asset_id),
            description=f"favorite {asset_id}",
        )

    def is_favorite(self, asset_id: str) -> bool:
        return bool(self.row(asset_id).is_favorite)

    def favorites_only_button(self) -> Any:
        from PySide6.QtWidgets import QToolButton

        button = self.root.findChild(
            QToolButton, "movix-media-panel-favorites-only"
        )
        if button is None:
            raise AssertionError("Media Panel has no favorites filter")
        return button

    def click_favorites_only(self) -> None:
        self._click_widget(
            self.favorites_only_button(), description="favorites filter"
        )

    def favorites_only_checked(self) -> bool:
        return bool(self.favorites_only_button().isChecked())

    def visible_asset_ids(self) -> tuple[str, ...]:
        return tuple(self._asset_grid().asset_ids())

    def relink_button(self) -> Any:
        """Return the real Media Panel Strict Relink entry."""
        from PySide6.QtWidgets import QToolButton

        button = self.root.findChild(
            QToolButton, "movix-media-panel-relink"
        )
        if button is None:
            raise AssertionError("Media Panel has no Relink entry")
        return button

    def relink_enabled(self) -> bool:
        return bool(self.relink_button().isEnabled())

    def click_relink(self) -> None:
        self._click_widget(
            self.relink_button(), description="Media Relink entry"
        )

    def hover_asset(self, asset_id: str) -> None:
        """Hover one Asset card with the real pointer."""

        from PySide6.QtCore import QPoint
        from PySide6.QtTest import QTest

        card = self.card(asset_id)
        QTest.mouseMove(card, card.rect().topLeft() + QPoint(2, 2))
        QTest.mouseMove(card, card.rect().center())
        self.process_events()

    def asset_tooltip(self, asset_id: str) -> str:
        """The hover detail a card presents for one Asset."""

        return self.card(asset_id).toolTip()

    def asset_accessible_name(self, asset_id: str) -> str:
        """The non-hover accessible detail of one Asset card."""

        return self.card(asset_id).accessibleName()

    def asset_card_rects(self) -> dict[str, Any]:
        """Grid geometry of every visible Asset card, keyed by Asset id."""

        return dict(self._asset_grid()._placements)

    def asset_grid_columns(self) -> int:
        """Resolved column count of the current uniform card grid."""

        return int(self._asset_grid()._columns)

    def scroll_asset_grid_to_bottom(self) -> None:
        bar = self._asset_grid().verticalScrollBar()
        bar.setValue(bar.maximum())
        self.process_events()

    def _row_summary(self, asset_id: str) -> Any:
        try:
            projection = self.row(asset_id)
        except AssertionError as error:
            return str(error)
        return (
            projection.thumbnail_state,
            projection.status_token,
            projection.thumbnail_artifact is not None,
        )

    def wait_for_thumbnail(
        self,
        asset_id: str,
        state: str,
        *,
        timeout_ms: int = 10_000,
    ) -> Any:
        self.wait_for(
            lambda: any(
                projection.asset_id == asset_id
                and projection.thumbnail_state == state
                for projection in self.root.projections
            ),
            description=f"Asset {asset_id} thumbnail state {state!r}",
            observe=lambda: self._row_summary(asset_id),
            timeout_ms=timeout_ms,
        )
        return self.row(asset_id)

    def assert_thumbnail_visible(self, asset_id: str) -> Any:
        projection = self.row(asset_id)
        if projection.thumbnail_artifact is None:
            raise AssertionError(
                f"Asset {asset_id} has no ready thumbnail artifact"
            )
        card = self.card(asset_id)
        if not card.isVisible():
            raise AssertionError(f"Asset {asset_id} card is not visible")
        if card.rect().isEmpty():
            raise AssertionError(
                f"Asset {asset_id} card has no visible geometry"
            )
        grid = self._asset_grid()
        viewport = grid.viewport()
        visible = card.geometry().intersected(viewport.rect())
        if visible.width() <= 0 or visible.height() <= 0:
            raise AssertionError(
                f"Asset {asset_id} card is outside the visible Media Panel area"
            )
        return projection

    def select_asset(self, asset_id: str) -> None:
        card = self.card(asset_id)
        self._click_widget(
            card,
            description=f"Media Panel Asset card {asset_id}",
            position=card.rect().center(),
        )
        self.wait_for(
            lambda: self._asset_grid().selected_asset_id == asset_id,
            description=f"Asset {asset_id} to become selected",
        )

    # -- session-only search / sort ---------------------------------------

    def _search_editor(self) -> Any:
        from PySide6.QtWidgets import QLineEdit

        return self.find_child(
            QLineEdit,
            "movix-media-panel-search",
            semantic="Media Panel search box",
        )

    def _sort_combo(self, object_name: str, semantic: str) -> Any:
        from PySide6.QtWidgets import QComboBox

        return self.find_child(QComboBox, object_name, semantic=semantic)

    def search_assets(self, text: str) -> None:
        """Type a search query into the real Media Panel search box."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        editor = self._search_editor()
        if not editor.isVisible() or not editor.isEnabled():
            raise AssertionError("Media Panel search box is not interactive")
        editor.setFocus()
        QTest.keyClick(
            editor,
            Qt.Key.Key_A,
            Qt.KeyboardModifier.ControlModifier,
        )
        QTest.keyClicks(editor, text)
        self.process_events()

    def clear_search(self) -> None:
        """Clear the search box with a real select-all + delete intent."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        editor = self._search_editor()
        if not editor.isVisible() or not editor.isEnabled():
            raise AssertionError("Media Panel search box is not interactive")
        editor.setFocus()
        QTest.keyClick(
            editor,
            Qt.Key.Key_A,
            Qt.KeyboardModifier.ControlModifier,
        )
        QTest.keyClick(editor, Qt.Key.Key_Delete)
        self.process_events()

    def search_text(self) -> str:
        return self._search_editor().text()

    def sort_field_names(self) -> tuple[str, ...]:
        combo = self._sort_combo(
            "movix-media-panel-sort-field",
            "Media Panel sort field selector",
        )
        return tuple(combo.itemText(index) for index in range(combo.count()))

    def sort_field_text(self) -> str:
        combo = self._sort_combo(
            "movix-media-panel-sort-field",
            "Media Panel sort field selector",
        )
        return combo.currentText()

    def sort_direction_names(self) -> tuple[str, ...]:
        combo = self._sort_combo(
            "movix-media-panel-sort-direction",
            "Media Panel sort direction selector",
        )
        return tuple(combo.itemText(index) for index in range(combo.count()))

    def sort_direction_text(self) -> str:
        combo = self._sort_combo(
            "movix-media-panel-sort-direction",
            "Media Panel sort direction selector",
        )
        return combo.currentText()

    def _select_combo_label(self, combo: Any, label: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        target_index = next(
            (
                index
                for index in range(combo.count())
                if combo.itemText(index) == label
            ),
            None,
        )
        if target_index is None:
            raise AssertionError(f"{label!r} is not an available option")
        if not combo.isVisible() or not combo.isEnabled():
            raise AssertionError(f"{label!r} selector is not interactive")
        combo.setFocus()
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(target_index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def select_sort_field(self, label: str) -> None:
        """Select a sort field through real combo keyboard interaction."""

        self._select_combo_label(
            self._sort_combo(
                "movix-media-panel-sort-field",
                "Media Panel sort field selector",
            ),
            label,
        )

    def select_sort_direction(self, label: str) -> None:
        """Select ascending/descending through real combo interaction."""

        self._select_combo_label(
            self._sort_combo(
                "movix-media-panel-sort-direction",
                "Media Panel sort direction selector",
            ),
            label,
        )

    def filter_assets(
        self,
        *,
        media_type: str | None = None,
        availability: str | None = None,
        usage: str | None = None,
    ) -> None:
        """Choose media filters through the real combo keyboard path."""
        for suffix, value in (
            ("type", media_type),
            ("availability", availability),
            ("usage", usage),
        ):
            if value is None:
                continue
            combo = self._sort_combo(
                f"movix-media-panel-filter-{suffix}",
                f"Media Panel {suffix} filter",
            )
            index = combo.findData(value)
            if index < 0:
                raise AssertionError(f"Unknown {suffix} filter: {value}")
            self._select_combo_label(combo, combo.itemText(index))

    def visible_asset_ids(self) -> tuple[str, ...]:
        return tuple(
            projection.asset_id for projection in self.root.projections
        )

    def visible_asset_names(self) -> tuple[str, ...]:
        return tuple(projection.name for projection in self.root.projections)

    def no_results_visible(self) -> bool:
        from PySide6.QtWidgets import QWidget

        page = self.root.findChild(QWidget, "movix-media-panel-no-results")
        return page is not None and not page.isHidden()

    def empty_state_visible(self) -> bool:
        from PySide6.QtWidgets import QWidget

        page = self.root.findChild(QWidget, "movix-media-panel-empty")
        return page is not None and not page.isHidden()

    def click_recheck(self) -> None:
        from PySide6.QtWidgets import QToolButton

        button = self.find_child(
            QToolButton,
            "movix-media-panel-recheck",
            semantic="Media Panel Recheck button",
        )
        self._click_widget(button, description="Media Panel Recheck button")

    def recheck_enabled(self) -> bool:
        """True while the selected Asset offers its explicit Retry."""

        from PySide6.QtWidgets import QToolButton

        button = self.find_child(
            QToolButton,
            "movix-media-panel-recheck",
            semantic="Media Panel Recheck button",
        )
        return bool(button.isEnabled())

    # -- controlled media bins --------------------------------------------

    def _bin_scope_tree(self) -> Any:
        from PySide6.QtWidgets import QTreeWidget

        return self.find_child(
            QTreeWidget, "movix-media-panel-bin-scope",
            semantic="Media Panel bin tree",
        )

    def _bin_scope_items(self) -> tuple[Any, ...]:
        from PySide6.QtWidgets import QTreeWidgetItemIterator

        iterator = QTreeWidgetItemIterator(self._bin_scope_tree())
        items = []
        while iterator.value():
            items.append(iterator.value())
            iterator += 1
        return tuple(items)

    def bin_scope_labels(self) -> tuple[str, ...]:
        return tuple(item.toolTip(0) for item in self._bin_scope_items())

    def current_bin_scope_key(self) -> str:
        from PySide6.QtCore import Qt

        item = self._bin_scope_tree().currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else ""

    def current_bin_scope_label(self) -> str:
        item = self._bin_scope_tree().currentItem()
        return item.toolTip(0) if item else ""

    def select_bin_scope(self, label: str) -> None:
        from PySide6.QtCore import Qt

        for item in self._bin_scope_items():
            if item.toolTip(0) == label or item.text(0) == label:
                self.select_bin_scope_key(item.data(0, Qt.ItemDataRole.UserRole))
                return
        raise AssertionError(f"Media Panel has no bin scope {label!r}")

    def select_bin_scope_key(self, key: str) -> None:
        """Navigate the real tree using keyboard expansion and selection."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        tree = self._bin_scope_tree()
        tree.setFocus()
        QTest.keyClick(tree, Qt.Key.Key_Home)
        for _ in range(len(self._bin_scope_items()) * 2 + 2):
            self.process_events()
            if self.current_bin_scope_key() == key:
                return
            item = tree.currentItem()
            if item is not None and item.childCount() and not item.isExpanded():
                QTest.keyClick(tree, Qt.Key.Key_Right)
            else:
                QTest.keyClick(tree, Qt.Key.Key_Down)
        raise AssertionError(f"Media Panel has no bin scope {key!r}")

    def drag_asset_to_bin(
        self, asset_id: str, key: str, *, release: bool = True
    ) -> None:
        from PySide6.QtCore import Qt

        tree = self._bin_scope_tree()
        item = next(item for item in self._bin_scope_items()
                    if item.data(0, Qt.ItemDataRole.UserRole) == key)
        tree.scrollToItem(item)
        self.process_events()
        point = tree.viewport().mapToGlobal(tree.visualItemRect(item).center())
        self.drag_asset_over(asset_id, (point,))
        if release:
            self.release_asset_drag(point)

    def toggle_asset_selection(self, asset_id: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        card = self.card(asset_id)
        QTest.mouseClick(
            card, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier,
            card.rect().center(),
        )
        self.process_events()

    def toggle_list_view(self) -> None:
        self._click_widget(
            self._bin_button("movix-media-panel-list-mode", "Media list view"),
            description="Media list view",
        )

    def locate_imported_assets(self) -> None:
        self._click_widget(
            self._bin_button("movix-media-panel-locate-import", "Import result"),
            description="Locate imported assets",
        )

    def bin_scope_summary(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(
            QLabel,
            "movix-media-panel-scope-summary",
            semantic="Media Panel scope summary",
        )
        return label.text()

    def _bin_button(self, object_name: str, semantic: str) -> Any:
        from PySide6.QtWidgets import QToolButton

        return self.find_child(QToolButton, object_name, semantic=semantic)

    def click_create_bin(self) -> None:
        self._click_widget(
            self._bin_button(
                "movix-media-panel-bin-create", "Media Panel New Bin entry"
            ),
            description="Media Panel New Bin entry",
        )

    def click_rename_bin(self) -> None:
        self._click_widget(
            self._bin_button(
                "movix-media-panel-bin-rename", "Media Panel Rename Bin entry"
            ),
            description="Media Panel Rename Bin entry",
        )

    def click_delete_bin(self) -> None:
        self._click_widget(
            self._bin_button(
                "movix-media-panel-bin-delete", "Media Panel Delete Bin entry"
            ),
            description="Media Panel Delete Bin entry",
        )

    def rename_bin_enabled(self) -> bool:
        return bool(
            self._bin_button(
                "movix-media-panel-bin-rename", "Media Panel Rename Bin entry"
            ).isEnabled()
        )

    def delete_bin_enabled(self) -> bool:
        return bool(
            self._bin_button(
                "movix-media-panel-bin-delete", "Media Panel Delete Bin entry"
            ).isEnabled()
        )

    def move_to_bin_labels(self) -> tuple[str, ...]:
        """The explicit move targets offered by the toolbar menu."""

        from PySide6.QtWidgets import QToolButton

        button = self._bin_button(
            "movix-media-panel-move-to-bin", "Media Panel Move to Bin entry"
        )
        menu = button.menu()
        if menu is None:
            raise AssertionError("Media Panel Move to Bin has no menu")
        return tuple(action.text() for action in menu.actions())

    def click_move_to_bin(self, label: str) -> None:
        """Trigger one move target from the real menu."""

        from PySide6.QtWidgets import QToolButton

        button = self._bin_button(
            "movix-media-panel-move-to-bin", "Media Panel Move to Bin entry"
        )
        menu = button.menu()
        if menu is None:
            raise AssertionError("Media Panel Move to Bin has no menu")
        action = next(
            (value for value in menu.actions() if value.text() == label),
            None,
        )
        if action is None:
            raise AssertionError(f"Move to Bin has no target {label!r}")
        if not button.isEnabled():
            raise AssertionError("Media Panel Move to Bin entry is disabled")
        action.trigger()
        self.process_events()

    def move_to_bin_enabled(self) -> bool:
        return bool(
            self._bin_button(
                "movix-media-panel-move-to-bin", "Media Panel Move to Bin entry"
            ).isEnabled()
        )

    def click_edit_asset_info(self) -> None:
        self._click_widget(
            self._bin_button(
                "movix-media-panel-edit-metadata", "Media Panel Asset Info entry"
            ),
            description="Media Panel Asset Info entry",
        )

    def edit_asset_info_enabled(self) -> bool:
        return bool(
            self._bin_button(
                "movix-media-panel-edit-metadata", "Media Panel Asset Info entry"
            ).isEnabled()
        )

    def selected_asset_ids(self) -> tuple[str, ...]:
        """The ordered multi-selection the toolbar batch actions address."""

        return tuple(self._asset_grid().selected_asset_ids)

    def proxy_mode_label(self) -> str:
        """The proxy policy control's text for the current selection.

        It is deliberately separate from the Program Monitor raster quality
        choice: proxy mode picks the decoded *file*, quality picks the preview
        raster size.
        """

        return str(
            self._bin_button(
                "movix-media-panel-proxy-mode",
                "Media Panel proxy mode entry",
            ).text()
        )

    def proxy_mode_enabled(self) -> bool:
        return bool(
            self._bin_button(
                "movix-media-panel-proxy-mode",
                "Media Panel proxy mode entry",
            ).isEnabled()
        )

    def click_proxy_mode(self, mode: str) -> None:
        """Activate one proxy policy action of the real Media Panel menu.

        The tool button owns the one QMenu; activating its action is exactly
        what the menu does, so the product path (intent -> session policy) is
        the one exercised here instead of poking the policy owner.
        """

        from PySide6.QtGui import QAction

        button = self._bin_button(
            "movix-media-panel-proxy-mode", "Media Panel proxy mode entry"
        )
        if not button.isEnabled():
            raise AssertionError("Media Panel proxy mode entry is disabled")
        action = self.root.findChild(
            QAction, f"movix-media-panel-proxy-mode-{mode}"
        )
        if action is None:
            raise AssertionError(f"proxy mode has no action {mode!r}")
        action.trigger()
        self.process_events()

    def proxy_retry_action(self) -> Any:
        """The explicit retry entry of the real Media Panel proxy menu."""

        from PySide6.QtGui import QAction

        action = self.root.findChild(
            QAction, "movix-media-panel-proxy-retry"
        )
        if action is None:
            raise AssertionError("Media Panel has no proxy retry entry")
        return action

    def proxy_retry_enabled(self) -> bool:
        """True while the selection offers an explicit proxy retry."""

        return bool(self.proxy_retry_action().isEnabled())

    def click_proxy_retry(self) -> None:
        """Activate the retry entry exactly as the proxy menu would."""

        action = self.proxy_retry_action()
        if not action.isEnabled():
            raise AssertionError("Media Panel proxy retry entry is disabled")
        action.trigger()
        self.process_events()

    def ctrl_click_asset(self, asset_id: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        card = self.card(asset_id)
        QTest.mouseClick(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.ControlModifier,
            card.rect().center(),
        )
        self.process_events()

    def shift_click_asset(self, asset_id: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        card = self.card(asset_id)
        QTest.mouseClick(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.ShiftModifier,
            card.rect().center(),
        )
        self.process_events()

    def click_remove_from_project(self) -> None:
        from PySide6.QtWidgets import QToolButton

        button = self.find_child(
            QToolButton,
            "movix-media-panel-remove",
            semantic="Media Panel Remove from Project button",
        )
        self._click_widget(
            button,
            description="Media Panel Remove from Project button",
        )

    def add_to_timeline_button(self) -> Any:
        """Return the Media Panel's single explicit Add entry."""

        from PySide6.QtWidgets import QToolButton

        return self.find_child(
            QToolButton,
            "movix-media-panel-add",
            semantic="Media Panel Add to Timeline button",
        )

    def click_add_to_timeline(self) -> None:
        """Activate the Media card Add entry with real pointer input."""

        self._click_widget(
            self.add_to_timeline_button(),
            description="Media Panel Add to Timeline button",
        )

    def add_to_timeline_enabled(self) -> bool:
        return bool(self.add_to_timeline_button().isEnabled())

    def add_feedback_text(self) -> str:
        """Return the Media Panel's explicit Add/refusal sentence."""

        from PySide6.QtWidgets import QLabel

        label = self.find_child(
            QLabel,
            "movix-media-panel-feedback",
            semantic="Media Panel feedback label",
        )
        return label.text() if label.isVisible() else ""

    def remove_action_enabled(self) -> bool:
        from PySide6.QtWidgets import QToolButton

        button = self.find_child(
            QToolButton,
            "movix-media-panel-remove",
            semantic="Media Panel Remove from Project button",
        )
        return bool(button.isEnabled())

    def press_delete_on_selection(self) -> None:
        """Send Delete to the focused Asset view, not the Timeline."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        grid = self._asset_grid()
        grid.setFocus(Qt.FocusReason.OtherFocusReason)
        self.process_events()
        QTest.keyClick(grid, Qt.Key.Key_Delete)
        self.process_events()

    def double_click_asset(self, asset_id: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        card = self.card(asset_id)
        position = card.rect().center()
        QTest.mouseClick(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            position,
        )
        QTest.mouseDClick(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            position,
        )
        self.process_events()

    def press_enter_on_asset(self, asset_id: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self.select_asset(asset_id)
        QTest.keyClick(self._asset_grid(), Qt.Key.Key_Return)
        self.process_events()

    def drag_asset_to(self, asset_id: str, global_point: Any) -> None:
        """Drag one Asset card to a global screen point with real pointer events.

        Qt routes every move/release of a held left button to the widget that
        received the press, so the card keeps receiving them after the pointer
        leaves its rectangle. The view reports the position, and the Timeline
        resolves the hit; the test only supplies real coordinates.
        """

        self.drag_asset_over(asset_id, (global_point,))
        self.release_asset_drag(global_point)

    def press_asset(self, asset_id: str) -> None:
        """Press one Asset card with a real left button, without moving."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        card = self.card(asset_id)
        QTest.mousePress(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            card.rect().center(),
        )
        self._drag_card = card
        self.process_events()

    def move_asset_drag(self, global_point: Any) -> None:
        """Move an already pressed Asset drag to one global screen point."""

        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication

        card = self._drag_card
        if card is None:
            raise AssertionError("no Media Panel card drag is active")
        local = card.mapFromGlobal(global_point)
        event = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(local),
            QPointF(card.mapToGlobal(local)),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(card, event)
        self.process_events()

    def drag_asset_over(
        self,
        asset_id: str,
        global_points: Any,
    ) -> None:
        """Press, drag across controls and hold the pointer without releasing."""

        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QApplication

        card = self.card(asset_id)
        self.press_asset(asset_id)
        start = card.rect().center()
        self.move_asset_drag(
            card.mapToGlobal(
                start + QPoint(QApplication.startDragDistance() + 8, 0)
            )
        )
        for point in global_points:
            self.move_asset_drag(point)

    def drag_preview(self) -> Any | None:
        """Return the Workspace follow-pointer drag preview, if any."""

        from PySide6.QtWidgets import QWidget

        top_level = self.root.window()
        return top_level.findChild(QWidget, "movix-media-drag-preview")

    def drag_preview_visible(self) -> bool:
        preview = self.drag_preview()
        return preview is not None and preview.isVisible()

    def drag_preview_asset_id(self) -> str | None:
        preview = self.drag_preview()
        return None if preview is None else preview.asset_id

    def drag_preview_name_text(self) -> str:
        preview = self.drag_preview()
        return "" if preview is None else preview.name_text

    def drag_preview_global_top_left(self) -> Any:
        preview = self.drag_preview()
        if preview is None:
            raise AssertionError("Media Panel drag preview does not exist")
        return preview.pos()

    def release_asset_drag(self, global_point: Any) -> None:
        """Release a drag started by :meth:`drag_asset_over`."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        card = self._drag_card
        if card is None:
            raise AssertionError("no Media Panel card drag is active")
        self._drag_card = None
        QTest.mouseRelease(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            card.mapFromGlobal(global_point),
        )
        self.process_events()

    def cancel_asset_drag(self) -> None:
        """Cancel an active Media Panel drag with a real Escape key press."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self._drag_card = None
        QTest.keyClick(self._asset_grid(), Qt.Key.Key_Escape)
        self.process_events()


class SourceMonitorDriver(QtSemanticDriver):
    """Drive Source Monitor transport and inspect its published projections."""

    _monitor_segment = "source"

    def _button(self, object_name: str) -> Any:
        from PySide6.QtWidgets import QPushButton, QToolButton

        button = self.root.findChild(QPushButton, object_name)
        if button is None:
            button = self.root.findChild(QToolButton, object_name)
        if button is None:
            raise AssertionError(f"Source Monitor has no control {object_name!r}")
        return button

    @property
    def projection(self) -> Any:
        return getattr(self.root, "current_projection", None)

    def is_playing(self) -> bool:
        proj = self.projection
        return proj.is_playing if proj is not None else False

    def is_empty(self) -> bool:
        proj = self.projection
        return proj.is_empty if proj is not None else True

    def is_source_end(self) -> bool:
        proj = self.projection
        return proj.is_source_end if proj is not None else False

    def can_step(self) -> bool:
        proj = self.projection
        return proj.can_step if proj is not None else False

    def is_audio_only(self) -> bool:
        proj = self.projection
        return proj.is_audio_only if proj is not None else False

    def media_status(self) -> str:
        proj = self.projection
        return proj.media_status if proj is not None else "empty"

    def position(self) -> Any:
        proj = self.projection
        return proj.position if proj is not None else None

    def duration(self) -> Any:
        proj = self.projection
        return proj.duration if proj is not None else None

    def source_range(self) -> Any:
        proj = self.projection
        return proj.source_range if proj is not None else None

    def timecode_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-source-timecode")
        return label.text()

    def stage_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-source-stage-info")
        return label.text()

    def media_badge_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-source-media-badge")
        return label.text()

    def range_display_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-source-range-display")
        return label.text()

    def audio_hint_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-source-audio-hint")
        return label.text()

    def hint_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-source-hint")
        return label.text() if label.isVisible() else ""

    def seek_via_slider_key(self, key: Any) -> None:
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSlider

        slider = self.find_child(QSlider, "movix-source-scrub-bar")
        self._reveal_monitor()
        if not slider.isVisible() or not slider.isEnabled():
            raise AssertionError("Source scrub bar slider is not interactive")
        slider.setFocus()
        QTest.keyClick(slider, key)
        self.process_events()

    def click_play(self) -> None:
        self._click_widget(
            self._button("movix-source-play"),
            description="Source Play button",
        )

    def click_pause(self) -> None:
        self._click_widget(
            self._button("movix-source-pause"),
            description="Source Pause button",
        )

    def click_stop(self) -> None:
        self._click_widget(
            self._button("movix-source-stop"),
            description="Source Stop button",
        )

    def step_next_frame(self) -> None:
        self._click_widget(
            self._button("movix-source-next-frame"),
            description="Source Next Frame button",
        )

    def step_previous_frame(self) -> None:
        self._click_widget(
            self._button("movix-source-prev-frame"),
            description="Source Previous Frame button",
        )

    def mark_in(self) -> None:
        self._click_widget(
            self._button("movix-source-mark-in"),
            description="Source Mark In button",
        )

    def mark_out(self) -> None:
        self._click_widget(
            self._button("movix-source-mark-out"),
            description="Source Mark Out button",
        )

    def clear_range(self) -> None:
        self._click_widget(
            self._button("movix-source-clear-range"),
            description="Source Clear Range button",
        )

    def clear_in(self) -> None:
        self._click_widget(
            self._button("movix-source-clear-in"),
            description="Source Clear In button",
        )

    def clear_out(self) -> None:
        self._click_widget(
            self._button("movix-source-clear-out"),
            description="Source Clear Out button",
        )

    def click_retry(self) -> None:
        button = self._button("movix-source-retry")
        if not button.isVisible():
            raise AssertionError("Source Retry button is not offered")
        self._click_widget(button, description="Source Retry button")

    def retry_button(self) -> Any:
        return self._button("movix-source-retry")

    def media_name_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-source-media-name")
        return label.text()

    def append_button(self) -> Any:
        return self._button("movix-source-append")

    def can_append(self) -> bool:
        return self.append_button().isEnabled()

    def append_pending(self) -> bool:
        return bool(getattr(self.root, "append_pending", lambda: False)())

    def click_append(self) -> None:
        button = self.append_button()
        if not button.isEnabled():
            raise AssertionError("Cannot click Append: button is disabled")
        self._click_widget(
            button,
            description="Source Append button",
        )

    def insert_button(self) -> Any:
        return self._button("movix-source-insert")

    def can_insert(self) -> bool:
        return self.insert_button().isEnabled()

    def insert_pending(self) -> bool:
        return bool(getattr(self.root, "insert_pending", lambda: False)())

    def click_insert(self) -> None:
        button = self.insert_button()
        if not button.isEnabled():
            raise AssertionError("Cannot click Insert: button is disabled")
        self._click_widget(
            button,
            description="Source Insert button",
        )

    def overwrite_button(self) -> Any:
        return self._button("movix-source-overwrite")

    def can_overwrite(self) -> bool:
        return self.overwrite_button().isEnabled()

    def overwrite_pending(self) -> bool:
        return bool(getattr(self.root, "overwrite_pending", lambda: False)())

    def click_overwrite(self) -> None:
        button = self.overwrite_button()
        if not button.isEnabled():
            raise AssertionError("Cannot click Overwrite: button is disabled")
        self._click_widget(
            button,
            description="Source Overwrite button",
        )

    def drag_scrub_fraction(self, fraction: float) -> None:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QSlider, QStyle, QStyleOptionSlider

        if fraction < 0.0 or fraction > 1.0:
            raise ValueError("scrub fraction must be between 0 and 1")
        slider = self.find_child(QSlider, "movix-source-scrub-bar")
        self._reveal_monitor()
        if not slider.isVisible() or not slider.isEnabled():
            raise AssertionError("Source scrub bar slider is not interactive")
        option = QStyleOptionSlider()
        slider.initStyleOption(option)
        handle = slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderHandle,
            slider,
        )
        groove = slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider,
            option,
            QStyle.SubControl.SC_SliderGroove,
            slider,
        )
        if handle.isNull() or groove.isNull():
            raise AssertionError("Source scrub bar has no slider geometry")
        start = handle.center()
        available = max(0, groove.width() - handle.width())
        target_x = groove.left() + handle.width() // 2 + round(
            available * fraction
        )
        target = QPoint(
            max(0, min(slider.width() - 1, target_x)),
            start.y(),
        )
        QTest.mousePress(
            slider,
            Qt.MouseButton.LeftButton,
            pos=start,
        )
        QTest.mouseMove(slider, target)
        QTest.mouseRelease(
            slider,
            Qt.MouseButton.LeftButton,
            pos=target,
        )
        self.process_events()

    def wait_for_position(self, target: Any, *, timeout_ms: int = 5_000) -> None:
        self.wait_for(
            lambda: self.position() == target,
            description=f"Source Monitor position to reach {target!r}",
            observe=lambda: self.position(),
            timeout_ms=timeout_ms,
        )

    def wait_for_playing(self, is_playing: bool, *, timeout_ms: int = 5_000) -> None:
        self.wait_for(
            lambda: self.is_playing() == is_playing,
            description=f"Source Monitor is_playing to be {is_playing!r}",
            observe=lambda: self.is_playing(),
            timeout_ms=timeout_ms,
        )

    def wait_for_media_status(self, status: str, *, timeout_ms: int = 5_000) -> None:
        self.wait_for(
            lambda: self.media_status() == status,
            description=f"Source Monitor media_status to be {status!r}",
            observe=lambda: self.media_status(),
            timeout_ms=timeout_ms,
        )

    def wait_for_source_end(self, *, timeout_ms: int = 5_000) -> None:
        self.wait_for(
            lambda: self.is_source_end(),
            description="Source Monitor to reach source end",
            observe=lambda: self.is_source_end(),
            timeout_ms=timeout_ms,
        )

    def wait_for_media_settled(self, *, timeout_ms: int = 20_000) -> None:
        """Wait for the loaded Asset's formal media admission to settle.

        The badge reports ``empty`` until the owner's fresh observation of the
        loaded Asset has produced a verdict, and the default source patches are
        derived only after that admission. A real user waits for the same
        visible state before using a placement command.
        """

        self.wait_for(
            lambda: self.media_status() != "empty",
            description="Source Monitor media admission to settle",
            observe=self.media_status,
            timeout_ms=timeout_ms,
        )

    # -- Source patch / track target session controls ------------------------

    def _patch_toggle(self, component: str) -> Any:
        from PySide6.QtWidgets import QPushButton

        if component not in ("video", "audio"):
            raise ValueError("component must be 'video' or 'audio'")
        return self.find_child(
            QPushButton,
            f"movix-source-patch-{component}-toggle",
            semantic=f"{component} source patch toggle",
        )

    def _patch_combo(self, component: str) -> Any:
        from PySide6.QtWidgets import QComboBox

        if component not in ("video", "audio"):
            raise ValueError("component must be 'video' or 'audio'")
        return self.find_child(
            QComboBox,
            f"movix-source-patch-{component}-target",
            semantic=f"{component} patch target selector",
        )

    def _patch_stream_combo(self, component: str) -> Any:
        from PySide6.QtWidgets import QComboBox

        if component not in ("video", "audio"):
            raise ValueError("component must be 'video' or 'audio'")
        return self.find_child(
            QComboBox,
            f"movix-source-patch-{component}-stream",
            semantic=f"{component} source stream selector",
        )

    def patch_stream_options(self, component: str) -> tuple[str, ...]:
        combo = self._patch_stream_combo(component)
        return tuple(
            combo.itemData(index)
            for index in range(combo.count())
            if isinstance(combo.itemData(index), str)
        )

    def patch_stream_id(self, component: str) -> str | None:
        proj = self.patch_projection()
        return proj.stream_id_for(component) if proj is not None else None

    def select_patch_stream(self, component: str, stream_id: str) -> None:
        """Select a patch source stream through real combo keyboard interaction."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        combo = self._patch_stream_combo(component)
        if not combo.isVisible() or not combo.isEnabled():
            raise AssertionError(
                f"{component} patch stream selector is not visible/interactive"
            )
        target_index = next(
            (
                index
                for index in range(combo.count())
                if combo.itemData(index) == stream_id
            ),
            None,
        )
        if target_index is None:
            raise AssertionError(
                f"{component} patch stream {stream_id!r} is not an available option"
            )
        combo.setFocus()
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(target_index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def patch_projection(self) -> Any:
        proj = self.projection
        return proj.target_patch if proj is not None else None

    def patch_audio_selected_stream_ids(self) -> tuple[str, ...]:
        """Q1-A ordered audio placement selection from the projection."""

        proj = self.patch_projection()
        if proj is None:
            return ()
        return tuple(proj.selected_stream_ids_for("audio"))

    def patch_audio_viewed_stream_id(self) -> str | None:
        proj = self.patch_projection()
        return proj.audio_viewed_stream_id if proj is not None else None

    def patch_audio_count_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(
            QLabel,
            "movix-source-patch-audio-count",
            semantic="selected audio stream count",
        )
        return label.text() if label.isVisible() else ""

    def select_audio_viewed_stream(self, stream_id: str) -> None:
        """Change the viewed audio stream through the real view selector."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self.find_child(
            QComboBox,
            "movix-source-patch-audio-view",
            semantic="viewed audio stream selector",
        )
        if not combo.isVisible() or not combo.isEnabled():
            raise AssertionError(
                "viewed audio stream selector is not visible/interactive"
            )
        target_index = next(
            (
                index
                for index in range(combo.count())
                if combo.itemData(index) == stream_id
            ),
            None,
        )
        if target_index is None:
            raise AssertionError(
                f"viewed audio stream {stream_id!r} is not an available option"
            )
        combo.setFocus()
        # Open the real popup and click the item, so picking the item that is
        # already displayed still produces the user intent (a keyboard step to
        # the same index would emit nothing) and no widget value is set
        # directly.
        QTest.keyClick(combo, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
        self.process_events()
        view = combo.view()
        if not view.isVisible():
            raise AssertionError("viewed audio stream selector popup did not open")
        item = view.visualRect(view.model().index(target_index, 0))
        if item.isNull() or item.isEmpty():
            raise AssertionError(
                f"viewed audio stream option {stream_id!r} has no clickable item"
            )
        QTest.mouseClick(
            view.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            item.center(),
        )
        self.process_events()

    def toggle_patch_audio_stream(self, stream_id: str) -> None:
        """Toggle one audio stream's placement check through the real button."""

        from PySide6.QtWidgets import QPushButton

        button = self.find_child(
            QPushButton,
            f"movix-source-patch-audio-select-{stream_id}",
            semantic=f"audio placement selection for {stream_id}",
        )
        if not button.isVisible() or not button.isEnabled():
            raise AssertionError(
                f"audio placement selection {stream_id!r} is not interactive"
            )
        self._click_widget(
            button,
            description=f"audio placement selection for {stream_id}",
        )

    def patch_enabled(self, component: str) -> bool:
        proj = self.patch_projection()
        return proj.enabled_for(component) if proj is not None else False

    def patch_target_track(self, component: str) -> str | None:
        proj = self.patch_projection()
        return proj.target_track_for(component) if proj is not None else None

    def patch_is_ready(self) -> bool:
        proj = self.patch_projection()
        return proj.is_ready if proj is not None else False

    def patch_blocker_codes(self) -> tuple[str, ...]:
        proj = self.patch_projection()
        return tuple(item.code for item in proj.blockers) if proj is not None else ()

    def patch_effective_range(self) -> Any:
        proj = self.patch_projection()
        return proj.effective_range if proj is not None else None

    def patch_hint_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, "movix-source-patch-hint")
        return label.text() if label.isVisible() else ""

    def patch_target_options(self, component: str) -> tuple[str, ...]:
        combo = self._patch_combo(component)
        return tuple(
            combo.itemData(index)
            for index in range(combo.count())
            if isinstance(combo.itemData(index), str)
        )

    def toggle_source_patch(self, component: str) -> None:
        self._click_widget(
            self._patch_toggle(component),
            description=f"{component} source patch toggle",
        )

    def select_patch_target(self, component: str, track_id: str) -> None:
        """Select a patch target track through real combo keyboard interaction."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        combo = self._patch_combo(component)
        if not combo.isEnabled():
            raise AssertionError(f"{component} patch target selector is disabled")
        target_index = next(
            (
                index
                for index in range(combo.count())
                if combo.itemData(index) == track_id
            ),
            None,
        )
        if target_index is None:
            raise AssertionError(
                f"{component} patch target {track_id!r} is not an available option"
            )
        combo.setFocus()
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(target_index):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def track_target_button(self, track_id: str) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self.find_child(
            QPushButton,
            f"movix-source-track-target-{track_id}",
            semantic=f"track target toggle for {track_id}",
        )

    def track_target_active(self, track_id: str) -> bool:
        return bool(self.track_target_button(track_id).isChecked())

    def track_target_accessible_name(self, track_id: str) -> str:
        return self.track_target_button(track_id).accessibleName()

    def track_target_enabled(self, track_id: str) -> bool:
        return bool(self.track_target_button(track_id).isEnabled())

    def toggle_track_target(self, track_id: str) -> None:
        self._click_widget(
            self.track_target_button(track_id),
            description=f"track target toggle for {track_id}",
        )

    def track_target_ids(self) -> tuple[str, ...]:
        proj = self.patch_projection()
        if proj is None:
            return ()
        return tuple(
            option.track_id for option in proj.track_options if option.is_target
        )


class ExportDriver(QtSemanticDriver):
    """Drive the product-bound Export panel and read its published state."""

    def _panel(self) -> Any:
        from PySide6.QtWidgets import QWidget

        return self.find_child(
            QWidget,
            "movix-export-panel",
            semantic="delivery panel",
        )

    def _widget(self, kind: Any, object_name: str, semantic: str) -> Any:
        panel = self._panel()
        widget = panel.findChild(kind, object_name)
        if widget is None:
            raise AssertionError(f"missing {semantic}")
        return widget

    def choose_purpose(self, row: int) -> None:
        """Pick a delivery purpose through the real combo box."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._widget(
            QComboBox,
            "movix-export-purpose",
            "delivery purpose",
        )
        self._click_widget(combo, description="delivery purpose")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(row):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def choose_preset(self, row: int) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._widget(
            QComboBox,
            "movix-export-preset",
            "delivery preset",
        )
        self._click_widget(combo, description="delivery preset")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(row):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def choose_captions(self, row: int) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QComboBox

        combo = self._widget(
            QComboBox,
            "movix-export-captions",
            "caption delivery policy",
        )
        self._click_widget(combo, description="caption delivery policy")
        QTest.keyClick(combo, Qt.Key.Key_Home)
        for _ in range(row):
            QTest.keyClick(combo, Qt.Key.Key_Down)
        QTest.keyClick(combo, Qt.Key.Key_Return)
        self.process_events()

    def set_delivery_range_explicit(self, start: int, end: int) -> None:
        """Switch to Sequence In/Out and type both frame bounds."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QRadioButton, QSpinBox

        explicit = self._widget(
            QRadioButton,
            "movix-export-range-explicit",
            "Sequence In/Out choice",
        )
        self._click_widget(explicit, description="Sequence In/Out choice")
        for object_name, value in (
            ("movix-export-range-in", start),
            ("movix-export-range-out", end),
        ):
            spin = self._widget(
                QSpinBox,
                object_name,
                object_name,
            )
            self._click_widget(spin, description=object_name)
            QTest.keyClick(
                spin,
                Qt.Key.Key_A,
                Qt.KeyboardModifier.ControlModifier,
            )
            QTest.keyClicks(spin, str(value))
            QTest.keyClick(spin, Qt.Key.Key_Tab)
        self.process_events()

    def set_delivery_range_full(self) -> None:
        from PySide6.QtWidgets import QRadioButton

        full = self._widget(
            QRadioButton,
            "movix-export-range-full",
            "full Sequence choice",
        )
        self._click_widget(full, description="full Sequence choice")
        self.process_events()

    def click_check(self) -> None:
        from PySide6.QtWidgets import QPushButton

        button = self._widget(
            QPushButton,
            "movix-export-check",
            "check delivery button",
        )
        self._click_widget(button, description="check delivery button")

    def click_enqueue(self) -> None:
        from PySide6.QtWidgets import QPushButton

        button = self._widget(
            QPushButton,
            "movix-export-enqueue",
            "add to queue button",
        )
        self._click_widget(button, description="add to queue button")

    def click_quick_export(self) -> None:
        from PySide6.QtWidgets import QPushButton

        button = self._widget(
            QPushButton,
            "movix-export-quick",
            "Quick Export button",
        )
        self._click_widget(button, description="Quick Export button")

    def click_clear_recent(self) -> None:
        from PySide6.QtWidgets import QPushButton

        button = self._widget(
            QPushButton,
            "movix-export-clear-recent",
            "clear recent deliveries button",
        )
        self._click_widget(button, description="clear recent deliveries")

    def summary_text(self) -> str:
        return self._label_text("movix-export-summary")

    def blockers_text(self) -> str:
        return self._label_text("movix-export-blockers")

    def task_status_text(self) -> str:
        return self._label_text("movix-export-task-status")

    def queue_task_ids(self) -> tuple[str, ...]:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QListWidget

        widget = self._widget(
            QListWidget,
            "movix-export-queue",
            "delivery queue",
        )
        return tuple(
            widget.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(widget.count())
        )

    def select_queue_row(self, row: int) -> None:
        from PySide6.QtWidgets import QListWidget

        widget = self._widget(
            QListWidget,
            "movix-export-queue",
            "delivery queue",
        )
        item = widget.item(row)
        if item is None:
            raise AssertionError("delivery queue row is missing")
        self._click_widget(widget, description="delivery queue")
        widget.setCurrentRow(row)
        self.process_events()

    def toggle_queue_pause(self) -> None:
        """Toggle the visible queue scheduling pause checkbox."""

        from PySide6.QtWidgets import QCheckBox

        checkbox = self._widget(
            QCheckBox,
            "movix-export-pause",
            "queue pause checkbox",
        )
        self._click_widget(checkbox, description="queue pause checkbox")

    def select_queue_task(self, task_id: str) -> None:
        """Select one delivery task by its exact owner identity."""

        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QListWidget

        widget = self._widget(
            QListWidget,
            "movix-export-queue",
            "delivery queue",
        )
        for row in range(widget.count()):
            if widget.item(row).data(Qt.ItemDataRole.UserRole) == task_id:
                self._click_widget(widget, description="delivery queue")
                widget.setCurrentRow(row)
                self.process_events()
                return
        raise AssertionError(f"delivery queue has no task {task_id}")

    def click_queue_retry(self) -> None:
        from PySide6.QtWidgets import QPushButton

        button = self._widget(
            QPushButton,
            "movix-export-queue-retry",
            "retry selected delivery task button",
        )
        self._click_widget(button, description="retry selected task")

    def redeliver_failed_enabled(self) -> bool:
        from PySide6.QtWidgets import QPushButton

        button = self._widget(
            QPushButton,
            "movix-export-redeliver",
            "deliver failed outputs button",
        )
        return bool(button.isEnabled())

    def click_redeliver_failed(self) -> None:
        from PySide6.QtWidgets import QPushButton

        button = self._widget(
            QPushButton,
            "movix-export-redeliver",
            "deliver failed outputs button",
        )
        if not button.isEnabled():
            raise AssertionError(
                "deliver failed outputs is disabled for this task"
            )
        self._click_widget(button, description="deliver failed outputs")

    def click_queue_remove(self) -> None:
        from PySide6.QtWidgets import QPushButton

        button = self._widget(
            QPushButton,
            "movix-export-queue-remove",
            "remove selected delivery task button",
        )
        self._click_widget(button, description="remove selected task")

    def click_queue_down(self) -> None:
        from PySide6.QtWidgets import QPushButton

        button = self._widget(
            QPushButton,
            "movix-export-queue-down",
            "move selected delivery task down button",
        )
        self._click_widget(button, description="move selected task down")

    def preset_names(self) -> tuple[str, ...]:
        from PySide6.QtWidgets import QComboBox

        combo = self._widget(
            QComboBox,
            "movix-export-preset",
            "delivery preset",
        )
        return tuple(combo.itemText(row) for row in range(combo.count()))

    def _button(self, object_name: str, semantic: str) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self.find_child(QPushButton, object_name, semantic=semantic)

    def _label_text(self, object_name: str) -> str:
        from PySide6.QtWidgets import QLabel

        label = self.find_child(QLabel, object_name)
        return label.text() if label.isVisible() else ""

    def start_button(self) -> Any:
        return self._button("movix-export-start", "Export start button")

    def click_start(self) -> None:
        button = self.start_button()
        if not button.isEnabled():
            raise AssertionError("Export start button is disabled")
        self._click_widget(button, description="Export start button")

    def status_text(self) -> str:
        return self._label_text("movix-export-status")

    def error_text(self) -> str:
        return self._label_text("movix-export-error")

    def receipt_text(self) -> str:
        return self._label_text("movix-export-receipt")

    def wait_for_status(self, predicate, *, description: str) -> None:
        self.wait_for(
            lambda: predicate(self.status_text()),
            description=description,
            observe=self.status_text,
            timeout_ms=180_000,
        )


class VoiceoverDriver(QtSemanticDriver):
    """Drive the real voiceover recording panel (``AUD-UC-002``).

    Every action goes through the visible control: the library Audio section
    card reveals the panel, the device/target choosers are driven with keyboard
    input, and recording starts/stops/adds through the real buttons. The panel's
    state queries read the projected labels, so a test asserts what the user can
    see instead of reaching into the recorder.
    """

    def _panel(self) -> Any:
        from PySide6.QtWidgets import QGroupBox

        return self.find_child(
            QGroupBox,
            "movix-voiceover-panel",
            semantic="voiceover recording panel",
        )

    def open_panel(self) -> None:
        """Reveal the panel through the library Audio card."""

        workspace = WorkspaceDriver(self.root, application=self.application)
        workspace.open_library_tool("audio", "record")
        panel = self._panel()
        self.wait_for(
            panel.isVisible,
            description="voiceover panel to become visible",
        )

    def _combo(self, object_name: str, semantic: str) -> Any:
        from PySide6.QtWidgets import QComboBox

        return self.find_child(QComboBox, object_name, semantic=semantic)

    def _choose(self, combo: Any, index: int, *, description: str) -> None:
        """Change a non-editable combo through arrow-key navigation."""

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        if index == combo.currentIndex():
            return
        self._click_widget(combo, description=description)
        step = 1 if index > combo.currentIndex() else -1
        key = Qt.Key.Key_Down if step > 0 else Qt.Key.Key_Up
        for _ in range(abs(index - combo.currentIndex())):
            QTest.keyClick(combo, key)
        self.process_events()

    def device_names(self) -> tuple[str, ...]:
        combo = self._combo("movix-voiceover-device", "recording device")
        return tuple(combo.itemText(index) for index in range(combo.count()))

    def select_device(self, index: int) -> None:
        self._choose(
            self._combo("movix-voiceover-device", "recording device"),
            index,
            description="recording device chooser",
        )

    def target_labels(self) -> tuple[str, ...]:
        combo = self._combo("movix-voiceover-target", "audio target")
        return tuple(combo.itemText(index) for index in range(combo.count()))

    def select_target(self, index: int) -> None:
        self._choose(
            self._combo("movix-voiceover-target", "audio target"),
            index,
            description="audio target chooser",
        )

    def target_index(self, label: str) -> int:
        labels = self.target_labels()
        if label not in labels:
            raise AssertionError(f"voiceover target {label!r} is not offered")
        return labels.index(label)

    def _button(self, object_name: str, semantic: str) -> Any:
        from PySide6.QtWidgets import QPushButton

        return self.find_child(QPushButton, object_name, semantic=semantic)

    def button_states(self) -> dict[str, bool]:
        return {
            "start": self._button(
                "movix-voiceover-start", "start recording"
            ).isEnabled(),
            "stop": self._button("movix-voiceover-stop", "stop").isEnabled(),
            "audition": self._button(
                "movix-voiceover-audition", "audition"
            ).isEnabled(),
            "discard": self._button(
                "movix-voiceover-discard", "discard"
            ).isEnabled(),
            "add": self._button(
                "movix-voiceover-add", "add to timeline"
            ).isEnabled(),
        }

    def click_start(self) -> None:
        self._click_widget(
            self._button("movix-voiceover-start", "start recording"),
            description="start recording",
        )

    def click_stop(self) -> None:
        self._click_widget(
            self._button("movix-voiceover-stop", "stop recording"),
            description="stop recording",
        )

    def click_audition(self) -> None:
        self._click_widget(
            self._button("movix-voiceover-audition", "audition"),
            description="audition recording",
        )

    def click_discard(self) -> None:
        self._click_widget(
            self._button("movix-voiceover-discard", "discard recording"),
            description="discard recording",
        )

    def click_add(self) -> None:
        self._click_widget(
            self._button("movix-voiceover-add", "add to timeline"),
            description="add recording to timeline",
        )

    def status_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        return self.find_child(QLabel, "movix-voiceover-status").text()

    def elapsed_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        return self.find_child(QLabel, "movix-voiceover-elapsed").text()

    def feedback_text(self) -> str:
        from PySide6.QtWidgets import QLabel

        return self.find_child(QLabel, "movix-voiceover-feedback").text()
