"""Application-level coordination for Movix."""

from .timeline_editing import TimelineEditCoordinator, TimelineEditResult

__all__ = [
    "TimelineEditCoordinator",
    "TimelineEditResult",
]
