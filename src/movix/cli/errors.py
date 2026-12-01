"""Stable failure vocabulary shared by the Movix CLI and MCP server."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Iterable, Mapping


class CliExitCode(IntEnum):
    """Process results of one headless invocation."""

    SUCCESS = 0
    FAILURE = 1
    USAGE = 2
    CANCELLED = 130


@dataclass(frozen=True, slots=True)
class OperationFailure(Exception):
    """One typed headless failure with a stable machine code.

    ``step`` and ``operation`` identify the failing batch member when a request
    carried an ordered operation list; both stay ``None`` for requests that are
    not batches.
    """

    code: str
    message: str
    step: int | None = None
    operation: str | None = None
    details: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code:
            raise ValueError("code must be a non-empty string")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("message must be a non-empty string")
        if self.step is not None:
            if isinstance(self.step, bool) or not isinstance(self.step, int):
                raise TypeError("step must be an integer or None")
            if self.step < 0:
                raise ValueError("step must be non-negative")
        if self.operation is not None and not isinstance(self.operation, str):
            raise TypeError("operation must be a string or None")
        for key, value in self.details:
            if not isinstance(key, str) or not key:
                raise ValueError("detail keys must be non-empty strings")
            if not isinstance(value, str):
                raise TypeError("detail values must be strings")
        Exception.__init__(self, self.message)

    @classmethod
    def at_step(
        cls,
        step: int,
        operation: str,
        code: str,
        message: str,
        *,
        details: Mapping[str, object] | Iterable[tuple[str, str]] = (),
    ) -> "OperationFailure":
        """Build one batch failure bound to its failing operation."""

        return cls(code, message, step=step, operation=operation, details=tuple(details))

    def to_json(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "code": self.code,
            "message": self.message,
        }
        if self.step is not None:
            payload["step"] = self.step
        if self.operation is not None:
            payload["operation"] = self.operation
        if self.details:
            payload["details"] = dict(self.details)
        return payload


class UsageError(Exception):
    """Raised for argv/parameter shapes the CLI rejects before any work."""

    def __init__(self, message: str, *, code: str = "invalid_arguments") -> None:
        self.code = code
        self.message = message
        super().__init__(message)

    def to_failure(self) -> OperationFailure:
        return OperationFailure(self.code, self.message)


__all__ = ("CliExitCode", "OperationFailure", "UsageError")
