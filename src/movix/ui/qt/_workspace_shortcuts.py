"""Private window-level Workspace keys: transport, mute, tools and focus.

The Program transport, the Timeline tool modes and every panel already have
real controls; this module adds the keyboard channel for the same intents
without inventing a second command path. Play/pause goes through the existing
``PLAYBACK_TOGGLE`` dispatch, mute triggers the window's own mute action, the
tool keys call the adapter's own mode setter, and the focus keys move keyboard
focus to the panel a user already sees.

One table drives both the handler and the ``F1`` reference, so a displayed key
can never drift from the code that implements it. The keys are scoped, not
global: navigation and tool keys only act while the Timeline or the Program
monitor owns focus, and nothing acts while a text field owns it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping

try:
    from PySide6.QtCore import QEvent, QObject, Qt
    from PySide6.QtWidgets import (
        QAbstractButton,
        QAbstractItemView,
        QApplication,
        QWidget,
    )
except ModuleNotFoundError as error:  # pragma: no cover - environment guard
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import FocusScope

from ._workspace_command_interaction import _focus_scope

TOGGLE = "playback.toggle"
PREVIOUS_FRAME = "playback.previous_frame"
NEXT_FRAME = "playback.next_frame"
GO_START = "playback.go_start"
GO_END = "playback.go_end"
MARK_IN = "timeline.mark_in"
MARK_OUT = "timeline.mark_out"
RECORD_IN = "timeline.record_in"
RECORD_OUT = "timeline.record_out"
MUTE_CLIP = "edit.set_clip_mute"
BLADE_TOOL = "timeline.blade_tool"
SELECT_TOOL = "timeline.select_tool"
FOCUS_MEDIA = "view.focus_media"
FOCUS_TIMELINE = "view.focus_timeline"
FOCUS_INSPECTOR = "view.focus_inspector"
FOCUS_ASSISTANT = "view.focus_assistant"
RESET_MONITOR_ZOOM = "view.reset_monitor_zoom"

_TIMELINE_SURFACES = frozenset({FocusScope.TIMELINE, FocusScope.PREVIEW})
_ANY_SURFACE = _TIMELINE_SURFACES | {FocusScope.GLOBAL}
#: Focus keys use Ctrl, which never types anything, so they work from a text
#: field too: Ctrl+3 must not depend on where the caret is.
_FOCUS_SURFACES = _ANY_SURFACE | {FocusScope.TEXT_INPUT}


@dataclass(frozen=True, slots=True)
class _KeyBinding:
    """One handled key: its identity, its chord, its scope and its F1 row."""

    token: str
    group: str
    key: int
    modifiers: Qt.KeyboardModifier
    keys: tuple[str, ...]
    label: str
    scopes: frozenset[FocusScope]
    repeatable: bool = False

    @property
    def scope_note(self) -> str:
        """How the F1 row must describe where this key works."""

        if self.scopes == _FOCUS_SURFACES:
            return "any"
        if self.scopes == _ANY_SURFACE:
            return "any_without_text"
        return "timeline"


_NONE = Qt.KeyboardModifier.NoModifier
_CONTROL = Qt.KeyboardModifier.ControlModifier
_SHIFT = Qt.KeyboardModifier.ShiftModifier

_BINDINGS: tuple[_KeyBinding, ...] = (
    _KeyBinding(
        TOGGLE, "playback", Qt.Key.Key_Space, _NONE,
        ("Space",), "Play/Pause", _ANY_SURFACE,
    ),
    _KeyBinding(
        PREVIOUS_FRAME, "playback", Qt.Key.Key_Left, _NONE,
        ("Left",), "Previous Frame", _TIMELINE_SURFACES, repeatable=True,
    ),
    _KeyBinding(
        NEXT_FRAME, "playback", Qt.Key.Key_Right, _NONE,
        ("Right",), "Next Frame", _TIMELINE_SURFACES, repeatable=True,
    ),
    _KeyBinding(
        GO_START, "playback", Qt.Key.Key_Home, _NONE,
        ("Home",), "Go to Sequence Start", _TIMELINE_SURFACES,
    ),
    _KeyBinding(
        GO_END, "playback", Qt.Key.Key_End, _NONE,
        ("End",), "Go to Sequence End", _TIMELINE_SURFACES,
    ),
    _KeyBinding(
        MARK_IN, "edit", Qt.Key.Key_I, _NONE,
        ("I",), "Mark Source In", _ANY_SURFACE,
    ),
    _KeyBinding(
        MARK_OUT, "edit", Qt.Key.Key_O, _NONE,
        ("O",), "Mark Source Out", _ANY_SURFACE,
    ),
    _KeyBinding(
        RECORD_IN, "edit", Qt.Key.Key_I, _SHIFT,
        ("Shift+I",), "Set Record In", _ANY_SURFACE,
    ),
    _KeyBinding(
        RECORD_OUT, "edit", Qt.Key.Key_O, _SHIFT,
        ("Shift+O",), "Set Record Out", _ANY_SURFACE,
    ),
    _KeyBinding(
        MUTE_CLIP, "edit", Qt.Key.Key_M, _NONE,
        ("M",), "Mute/Unmute Audio Clip", _ANY_SURFACE,
    ),
    _KeyBinding(
        BLADE_TOOL, "edit", Qt.Key.Key_C, _NONE,
        ("C",), "Blade Tool", _TIMELINE_SURFACES,
    ),
    _KeyBinding(
        SELECT_TOOL, "edit", Qt.Key.Key_V, _NONE,
        ("V",), "Selection Tool", _TIMELINE_SURFACES,
    ),
    _KeyBinding(
        FOCUS_MEDIA, "view", Qt.Key.Key_1, _CONTROL,
        ("Ctrl+1",), "Focus Media Panel", _FOCUS_SURFACES,
    ),
    _KeyBinding(
        FOCUS_TIMELINE, "view", Qt.Key.Key_2, _CONTROL,
        ("Ctrl+2",), "Focus Timeline", _FOCUS_SURFACES,
    ),
    _KeyBinding(
        FOCUS_INSPECTOR, "view", Qt.Key.Key_3, _CONTROL,
        ("Ctrl+3",), "Focus Inspector", _FOCUS_SURFACES,
    ),
    _KeyBinding(
        FOCUS_ASSISTANT, "view", Qt.Key.Key_4, _CONTROL,
        ("Ctrl+4",), "Focus Assistant", _FOCUS_SURFACES,
    ),
    _KeyBinding(
        RESET_MONITOR_ZOOM, "view", Qt.Key.Key_0, _CONTROL,
        ("Ctrl+0",), "Reset Monitor Zoom", _TIMELINE_SURFACES,
    ),
)

#: token -> (group, keys, English source label). Derived from the one binding
#: table above, so the F1 rows cannot drift from the handled chords.
WORKSPACE_SHORTCUTS: tuple[tuple[str, str, tuple[str, ...], str], ...] = tuple(
    (binding.token, binding.group, binding.keys, binding.label)
    for binding in _BINDINGS
)

_BY_CHORD: dict[tuple[int, int], _KeyBinding] = {
    (int(binding.key), int(binding.modifiers.value)): binding
    for binding in _BINDINGS
}

def scope_note_for(token: str) -> str:
    """Return how one token's F1 row must describe its focus scope."""

    for binding in _BINDINGS:
        if binding.token == token:
            return binding.scope_note
    return "timeline"


_MODIFIER_MASK = (
    Qt.KeyboardModifier.ControlModifier
    | Qt.KeyboardModifier.AltModifier
    | Qt.KeyboardModifier.MetaModifier
    | Qt.KeyboardModifier.ShiftModifier
)


class _WorkspaceKeyRouter(QObject):
    """Route one Workspace key to its callback when the focus scope allows it."""

    def __init__(
        self,
        parent: QObject,
        callbacks: Mapping[str, Callable[[], None]],
    ) -> None:
        super().__init__(parent)
        self._callbacks = dict(callbacks)
        application = QApplication.instance()
        if application is None:
            raise RuntimeError("QApplication must exist before Workspace keys")
        self._application = application
        application.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() is not QEvent.Type.KeyPress:
            return False
        callback = self._resolve(watched, event)
        if callback is None:
            return False
        callback()
        return True

    def _resolve(
        self, watched: QObject, event: QEvent
    ) -> Callable[[], None] | None:
        """Return the callback this key press really belongs to, if any.

        The receiving widget decides the scope, not ``focusWidget()``: a key
        that is already being delivered to a text field belongs to that field
        even while the application focus bookkeeping is still catching up. That
        is what keeps a freshly focused search box from losing an ``o`` to a
        Workspace action.
        """

        chord = (
            int(event.key()),
            int((event.modifiers() & _MODIFIER_MASK).value),
        )
        binding = _BY_CHORD.get(chord)
        if binding is None:
            return None
        if event.isAutoRepeat() and not binding.repeatable:
            return None
        if self._application.activeModalWidget() is not None:
            return None
        if self._application.activePopupWidget() is not None:
            return None
        target = watched if isinstance(watched, QWidget) else None
        if target is None:
            target = self._application.focusWidget()
        # Space is the activation key of a button or a list entry. A focused
        # control keeps it; the transport only takes Space where nothing else
        # means to use it.
        if binding.token is TOGGLE and isinstance(
            target, (QAbstractButton, QAbstractItemView)
        ):
            return None
        scope = _focus_scope(target)
        if scope not in binding.scopes:
            return None
        return self._callbacks.get(binding.token)

    def detach(self) -> None:
        self._application.removeEventFilter(self)


__all__: list[str] = []
