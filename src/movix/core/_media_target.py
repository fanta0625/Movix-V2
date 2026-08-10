"""Immutable semantic media target values.

This module deliberately contains only host-independent lexical validation.
Document URI decoding and media I/O belong to later Core and media boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TypeAlias


class MediaPathFlavor(str, Enum):
    WINDOWS = "windows"
    POSIX = "posix"


class _MediaTargetValidationError(ValueError):
    """Private validation failure for a candidate semantic media target."""

    def __init__(self, message: str, *, field: str, reason: str) -> None:
        super().__init__(message)
        self.field = field
        self.reason = reason


@dataclass(frozen=True, slots=True)
class LocalSemanticMediaTarget:
    path_flavor: MediaPathFlavor
    normalized_absolute_path: str

    def __post_init__(self) -> None:
        flavor = _coerce_path_flavor(self.path_flavor)
        _validate_local_path(flavor, self.normalized_absolute_path)
        object.__setattr__(self, "path_flavor", flavor)

    @property
    def resolved_location_key(self) -> str:
        return _resolved_location_key(self)


@dataclass(frozen=True, slots=True)
class OpaqueLegacyMediaTarget:
    locator: str

    def __post_init__(self) -> None:
        if not isinstance(self.locator, str):
            raise _MediaTargetValidationError(
                "Opaque legacy locator must be a string",
                field="locator",
                reason="invalid_opaque_locator",
            )
        if not self.locator or not self.locator.strip():
            raise _MediaTargetValidationError(
                "Opaque legacy locator must be non-empty",
                field="locator",
                reason="invalid_opaque_locator",
            )


SemanticMediaTarget: TypeAlias = (
    LocalSemanticMediaTarget | OpaqueLegacyMediaTarget
)


def _coerce_path_flavor(value: object) -> MediaPathFlavor:
    if isinstance(value, MediaPathFlavor):
        return value
    if isinstance(value, str):
        try:
            return MediaPathFlavor(value)
        except ValueError:
            pass
    raise _MediaTargetValidationError(
        "Path flavor must be the closed value 'windows' or 'posix'",
        field="path_flavor",
        reason="unsupported_path_flavor",
    )


def _validate_local_path(flavor: MediaPathFlavor, path: object) -> None:
    if not isinstance(path, str):
        raise _MediaTargetValidationError(
            "Normalized absolute path must be a string",
            field="normalized_absolute_path",
            reason="invalid_local_path",
        )
    if not path or "\x00" in path or "\\" in path:
        raise _MediaTargetValidationError(
            "Normalized absolute path contains an invalid character",
            field="normalized_absolute_path",
            reason="invalid_local_path",
        )
    if flavor is MediaPathFlavor.WINDOWS:
        _validate_windows_path(path)
    else:
        _validate_posix_path(path)


def _validate_windows_path(path: str) -> None:
    if path.startswith("//"):
        if path.startswith("///"):
            _invalid_local_path("UNC path has an invalid root")
        _validate_segments(path[2:].split("/"), minimum=2)
        return

    if (
        len(path) < 3
        or not ("A" <= path[0] <= "Z")
        or path[1] != ":"
        or path[2] != "/"
    ):
        _invalid_local_path("Windows path must have an uppercase drive root or UNC root")
    if path == path[:3]:
        return
    _validate_segments(path[3:].split("/"), minimum=1)


def _validate_posix_path(path: str) -> None:
    if path == "/":
        return
    if not path.startswith("/") or path.startswith("//"):
        _invalid_local_path("POSIX path must have a single root separator")
    _validate_segments(path[1:].split("/"), minimum=1)


def _validate_segments(segments: list[str], *, minimum: int) -> None:
    if len(segments) < minimum or any(
        not segment or segment in (".", "..") for segment in segments
    ):
        _invalid_local_path("Path contains an incomplete or non-canonical segment")


def _invalid_local_path(message: str) -> None:
    raise _MediaTargetValidationError(
        message,
        field="normalized_absolute_path",
        reason="invalid_local_path",
    )


def _resolved_location_key(target: LocalSemanticMediaTarget) -> str:
    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("Resolved location keys require a local semantic target")
    return (
        "local-path.v0.1|"
        f"{target.path_flavor.value}|{target.normalized_absolute_path}"
    )
