"""Application-level coordination for Movix."""

from .bootstrap import (
    DesktopBootstrapResult,
    LinkedAVBootstrapRequest,
    bootstrap_linked_av_project,
    open_project_for_editing,
)
from .preview import PreviewCoordinator
from .preview_audio import (
    PreviewAudioResolution,
    PreviewAudioSilenceReason,
    ResolvedPreviewAudioContent,
    ResolvedPreviewAudioSilence,
    ResolvedPreviewOutsideTimeline,
    resolve_preview_audio_at,
)
from .timeline_editing import TimelineEditCoordinator, TimelineEditResult

__all__ = [
    "DesktopBootstrapResult",
    "LinkedAVBootstrapRequest",
    "PreviewAudioResolution",
    "PreviewAudioSilenceReason",
    "PreviewCoordinator",
    "ResolvedPreviewAudioContent",
    "ResolvedPreviewAudioSilence",
    "ResolvedPreviewOutsideTimeline",
    "TimelineEditCoordinator",
    "TimelineEditResult",
    "bootstrap_linked_av_project",
    "open_project_for_editing",
    "resolve_preview_audio_at",
]
