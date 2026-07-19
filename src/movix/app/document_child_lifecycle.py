from __future__ import annotations

from typing import Protocol


class DocumentExportLifecyclePort(Protocol):
    """App-owned lifecycle view of one document's export coordinator."""

    @property
    def has_active_job(self) -> bool: ...

    def cancel(self) -> object:
        """Accept a cooperative cancel intent without implying terminal state."""
        ...

    def close(self) -> object:
        """Return only after full close; raise while retryable work remains."""
        ...


class DocumentPreviewLifecyclePort(Protocol):
    """App-owned lifecycle view of one document's preview coordinator."""

    def close(self) -> object:
        """Return only after full close; raise while retryable work remains."""
        ...


__all__ = [
    "DocumentExportLifecyclePort",
    "DocumentPreviewLifecyclePort",
]
