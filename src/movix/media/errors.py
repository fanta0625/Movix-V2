from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass
from typing import Mapping


MediaErrorDetails = tuple[tuple[str, str], ...]

_EXCEPTION_STATE_FIELDS = frozenset(
    {
        "__traceback__",
        "__cause__",
        "__context__",
        "__suppress_context__",
        "__notes__",
    }
)
"""State the interpreter itself assigns while an exception propagates."""


@dataclass(frozen=True, slots=True)
class MediaError(Exception):
    """A stable, backend-independent media boundary failure."""

    code: str
    message: str
    container_stream_index: int | None = None
    details: MediaErrorDetails = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code:
            raise ValueError("MediaError code must be a non-empty string")
        if not isinstance(self.message, str):
            raise TypeError("MediaError message must be a string")
        if self.container_stream_index is not None and (
            isinstance(self.container_stream_index, bool)
            or not isinstance(self.container_stream_index, int)
            or self.container_stream_index < 0
        ):
            raise ValueError(
                "MediaError container_stream_index must be non-negative or None"
            )
        try:
            details = tuple(tuple(pair) for pair in self.details)
        except (TypeError, ValueError) as error:
            raise TypeError("MediaError details must contain string pairs") from error
        if any(
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
            for pair in details
        ):
            raise TypeError("MediaError details must contain string pairs")
        object.__setattr__(self, "details", tuple(sorted(details)))
        Exception.__init__(self, self.message)

    def __str__(self) -> str:
        return self.message


def _media_error_setattr(
    self: MediaError,
    name: str,
    value: object,
) -> None:
    """Keep the domain fields frozen but let the exception protocol work.

    A frozen dataclass exception that refuses ``__traceback__`` breaks every
    ``with`` block: ``contextlib`` re-raises the value and assigns that field,
    so a typed media failure raised inside a context manager (for example a
    decode inside the filmstrip's interactive-priority ``with``) became a
    ``FrozenInstanceError`` and lost its code and message.
    """

    if name in _EXCEPTION_STATE_FIELDS:
        object.__setattr__(self, name, value)
        return
    raise FrozenInstanceError(f"cannot assign to field {name!r}")


# ``dataclass(frozen=True)`` owns ``__setattr__`` inside the class body, so the
# exception-protocol allowance is installed on the finished class.
MediaError.__setattr__ = _media_error_setattr  # type: ignore[method-assign]


def _media_error(
    code: str,
    message: str,
    *,
    container_stream_index: int | None = None,
    details: Mapping[str, object] | None = None,
) -> MediaError:
    frozen_details = tuple(
        sorted(
            (key, value if isinstance(value, str) else repr(value))
            for key, value in (details or {}).items()
        )
    )
    return MediaError(
        code=code,
        message=message,
        container_stream_index=container_stream_index,
        details=frozen_details,
    )


__all__ = ["MediaError", "MediaErrorDetails"]
