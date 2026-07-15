"""Application-level coordination for Movix."""

from .bootstrap import (
    DesktopBootstrapResult,
    LinkedAVBootstrapRequest,
    bootstrap_linked_av_project,
    open_project_for_editing,
)
from .preview import PreviewCoordinator
from .timeline_editing import TimelineEditCoordinator, TimelineEditResult

__all__ = [
    "DesktopBootstrapResult",
    "LinkedAVBootstrapRequest",
    "PreviewCoordinator",
    "TimelineEditCoordinator",
    "TimelineEditResult",
    "bootstrap_linked_av_project",
    "open_project_for_editing",
]
