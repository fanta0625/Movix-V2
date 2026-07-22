from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class _CanvasPreset(str, Enum):
    """The only semantic Canvas choices owned by the active document session."""

    LANDSCAPE = "landscape"
    PORTRAIT = "portrait"


@dataclass(frozen=True, slots=True)
class _CanvasSessionSnapshot:
    """An immutable observation of one active Canvas session."""

    session_id: str
    selected_preset: _CanvasPreset | None

    def __post_init__(self) -> None:
        _validate_session_id(self.session_id)
        _validate_preset(self.selected_preset, allow_none=True)


class _CanvasSessionStaleError(ValueError):
    """Raised when a Canvas mutation does not target the active session."""


class _CanvasSessionState:
    """Keep the current document session's semantic Canvas choice private."""

    __slots__ = ("_session_id", "_selected_preset")

    def __init__(self) -> None:
        self._session_id: str | None = None
        self._selected_preset: _CanvasPreset | None = None

    def activate_ready_session(
        self,
        *,
        session_id: str,
    ) -> _CanvasSessionSnapshot:
        """Activate a fresh READY session or confirm the current one idempotently."""

        _validate_session_id(session_id)
        if self._session_id != session_id:
            self._session_id = session_id
            self._selected_preset = None
        return self._snapshot()

    def select(
        self,
        *,
        session_id: str,
        preset: _CanvasPreset,
    ) -> _CanvasSessionSnapshot:
        """Commit one semantic Canvas choice for the exact active session."""

        _validate_session_id(session_id)
        _validate_preset(preset)
        self._require_active_session(session_id)
        self._selected_preset = preset
        return self._snapshot()

    def observe(self, *, session_id: str) -> _CanvasSessionSnapshot | None:
        """Return the exact session's immutable Canvas observation, if active."""

        _validate_session_id(session_id)
        if self._session_id != session_id:
            return None
        return self._snapshot()

    def clear_session(self, *, session_id: str) -> None:
        """Clear the exact active session after its document reaches a terminal state."""

        _validate_session_id(session_id)
        self._require_active_session(session_id)
        self._session_id = None
        self._selected_preset = None
        return None

    def _require_active_session(self, session_id: str) -> None:
        if self._session_id != session_id:
            raise _CanvasSessionStaleError("Canvas session is stale")

    def _snapshot(self) -> _CanvasSessionSnapshot:
        session_id = self._session_id
        if session_id is None:
            raise RuntimeError("an inactive Canvas session cannot produce a snapshot")
        return _CanvasSessionSnapshot(
            session_id=session_id,
            selected_preset=self._selected_preset,
        )


def _validate_session_id(value: object) -> None:
    if not isinstance(value, str):
        raise TypeError("session_id must be a string")
    if not value.strip():
        raise ValueError("session_id must be non-empty")


def _validate_preset(value: object, *, allow_none: bool = False) -> None:
    if allow_none and value is None:
        return
    if type(value) is not _CanvasPreset:
        raise TypeError("preset must be a _CanvasPreset")
