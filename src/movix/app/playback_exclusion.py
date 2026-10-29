"""Platform-independent mutual playback arbitration protocol between Source and Program.

Final production consumer: movix.ui.qt _WorkspacePreviewRuntime (Program side)
and _WorkspaceSourceRuntime (Source side), WorkspaceWindow tab lifecycle.
Next wiring gate: Workspace per-tab runtime composition and transport event delegation.
Deletion condition: Only deleted or replaced if the dual-monitor mutual playback
policy (OPEN-057) is superseded by an accepted ADR/Contract.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import Enum
from typing import Protocol, runtime_checkable


class PlaybackTargetKind(str, Enum):
    """Identifies which monitor target is requesting or performing playback."""

    SOURCE = "source"
    PROGRAM = "program"
    AUDITION = "audition"


@runtime_checkable
class PlaybackNotificationPort(Protocol):
    """Protocol for notifying a playback arbiter of playback transport transitions."""

    def notify_playing(self, target: PlaybackTargetKind) -> None:
        """Notify the arbiter that target has started or resumed playback."""
        ...

    def notify_paused(self, target: PlaybackTargetKind) -> None:
        """Notify the arbiter that target has paused or ended playback."""
        ...


class PlaybackExclusionArbiter:
    """Platform-independent arbiter enforcing OPEN-057 mutual exclusive playback.

    Enforces OPEN-057 (Option A):
    - Starting playback in Source immediately notifies Program to pause and stop audio.
    - Starting playback in Program immediately notifies Source to pause and stop audio.
    - Only the playing monitor is permitted to emit audio.
    - Neither coordinator holds a direct reference to the other coordinator.
    - Decoupled via pause callbacks registered per target.
    - Idempotent: repeated play/pause, unregister, closed state, and late
      notifications are handled safely without side effects.
    - Never mutates Project, history, dirty, or project revision.
    """

    def __init__(self) -> None:
        self._source_pause_callback: Callable[[], None] | None = None
        self._program_pause_callback: Callable[[], None] | None = None
        self._audition_pause_callback: Callable[[], None] | None = None
        self._active_target: PlaybackTargetKind | None = None
        self._is_closed: bool = False

    @property
    def is_closed(self) -> bool:
        return self._is_closed

    @property
    def active_target(self) -> PlaybackTargetKind | None:
        return self._active_target

    def register_source(self, on_pause: Callable[[], None]) -> None:
        """Register the pause callback for Source Monitor."""
        if not callable(on_pause):
            raise TypeError("on_pause callback must be callable")
        self._source_pause_callback = on_pause

    def register_program(self, on_pause: Callable[[], None]) -> None:
        """Register the pause callback for Program Monitor."""
        if not callable(on_pause):
            raise TypeError("on_pause callback must be callable")
        self._program_pause_callback = on_pause

    def register_audition(self, on_pause: Callable[[], None]) -> None:
        """Register the pause callback for the Media Panel card audition."""
        if not callable(on_pause):
            raise TypeError("on_pause callback must be callable")
        self._audition_pause_callback = on_pause

    def unregister_audition(self) -> None:
        """Unregister the audition pause callback."""
        self._audition_pause_callback = None
        if self._active_target is PlaybackTargetKind.AUDITION:
            self._active_target = None

    def unregister_source(self) -> None:
        """Unregister the Source Monitor pause callback."""
        self._source_pause_callback = None
        if self._active_target is PlaybackTargetKind.SOURCE:
            self._active_target = None

    def unregister_program(self) -> None:
        """Unregister the Program Monitor pause callback."""
        self._program_pause_callback = None
        if self._active_target is PlaybackTargetKind.PROGRAM:
            self._active_target = None

    def notify_playing(self, target: PlaybackTargetKind) -> None:
        """A monitor has begun playback; pause the other monitor."""
        if self._is_closed:
            return
        if not isinstance(target, PlaybackTargetKind):
            raise TypeError(f"target must be a PlaybackTargetKind, got {type(target).__name__}")

        self._active_target = target

        if target is PlaybackTargetKind.SOURCE:
            for callback in (
                self._program_pause_callback,
                self._audition_pause_callback,
            ):
                if callback is not None:
                    try:
                        callback()
                    except Exception:
                        pass
        elif target is PlaybackTargetKind.PROGRAM:
            for callback in (
                self._source_pause_callback,
                self._audition_pause_callback,
            ):
                if callback is not None:
                    try:
                        callback()
                    except Exception:
                        pass
        elif target is PlaybackTargetKind.AUDITION:
            for callback in (
                self._source_pause_callback,
                self._program_pause_callback,
            ):
                if callback is not None:
                    try:
                        callback()
                    except Exception:
                        pass

    def notify_paused(self, target: PlaybackTargetKind) -> None:
        """A monitor has paused; clear active_target if it was this target."""
        if self._is_closed:
            return
        if self._active_target is target:
            self._active_target = None

    def pause_all(self) -> None:
        """Pause all monitors (e.g. on foreground loss during tab switch or window minimize)."""
        if self._is_closed:
            return
        self._active_target = None

        if self._source_pause_callback is not None:
            try:
                self._source_pause_callback()
            except Exception:
                pass

        if self._program_pause_callback is not None:
            try:
                self._program_pause_callback()
            except Exception:
                pass

        if self._audition_pause_callback is not None:
            try:
                self._audition_pause_callback()
            except Exception:
                pass

    def close(self) -> None:
        """Close the arbiter and unregister all callbacks."""
        self._is_closed = True
        self._active_target = None
        self._source_pause_callback = None
        self._program_pause_callback = None
        self._audition_pause_callback = None


__all__ = [
    "PlaybackExclusionArbiter",
    "PlaybackNotificationPort",
    "PlaybackTargetKind",
]
