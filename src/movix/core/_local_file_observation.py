"""Private immutable value for one observed local filesystem object.

This module owns only the platform-independent in-memory shape of a single
observed local file and its strict field invariants. Capturing the value from
the real filesystem, comparing it against the live object, and every platform
or publication primitive belong to the consumer that needs them. The value
performs no I/O and never touches ``Project``, history or persistence.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class LocalFileType(str, Enum):
    """Closed physical kind of the object the path named when observed."""

    MISSING = "missing"
    REGULAR_FILE = "regular_file"
    DIRECTORY = "directory"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class LocalFileObservation:
    """Direction-free facts about one local path at a single observation time.

    ``canonical_path`` is the canonical absolute path the observer resolved.
    ``file_type`` records existence and physical kind; a ``MISSING`` value
    cannot carry identity facts, and any existing value must carry the full
    device/file-id/size/timestamp tuple. The value never hashes content, so it
    cannot distinguish an in-place rewrite that restores the exact size and
    timestamps.
    """

    canonical_path: str
    file_type: LocalFileType
    device: int | None = None
    file_id: int | None = None
    size_bytes: int | None = None
    mtime_ns: int | None = None
    ctime_ns: int | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.canonical_path, str)
            or not self.canonical_path
        ):
            raise ValueError(
                "LocalFileObservation canonical_path must be non-empty"
            )
        if not isinstance(self.file_type, LocalFileType):
            raise TypeError(
                "LocalFileObservation file_type must be a LocalFileType"
            )
        facts = (
            ("device", self.device),
            ("file_id", self.file_id),
            ("size_bytes", self.size_bytes),
            ("mtime_ns", self.mtime_ns),
            ("ctime_ns", self.ctime_ns),
        )
        if self.file_type is LocalFileType.MISSING:
            if any(value is not None for _, value in facts):
                raise ValueError(
                    "a missing local file cannot carry identity facts"
                )
            return
        for field_name, value in facts:
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(
                    f"LocalFileObservation {field_name} must be an integer"
                )
        if self.size_bytes < 0:
            raise ValueError(
                "an existing local file cannot have a negative size"
            )

    @property
    def existed(self) -> bool:
        return self.file_type is not LocalFileType.MISSING

    @property
    def is_regular_file(self) -> bool:
        return self.file_type is LocalFileType.REGULAR_FILE

    @property
    def identity_key(self) -> str | None:
        """Return a stable device/file-id key, or None when the path was absent."""
        if not self.existed or self.device is None or self.file_id is None:
            return None
        return f"object:{self.device}:{self.file_id}"


__all__ = ["LocalFileObservation", "LocalFileType"]
