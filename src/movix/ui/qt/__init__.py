"""Qt renderers for Movix UI ViewModels."""

try:
    from movix.ui import MoveClipIntent, TrimClipEndIntent, TrimClipStartIntent

    from .fake_media import FakeMediaAdapter
    from .preview_panel import ReferencePreviewPanel
    from .real_media import QtPreviewFrame, RealMediaAdapter, decode_preview_frame
    from .timeline_scene import TimelineScene
    from .timeline_view import TimelineView
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

__all__ = [
    "FakeMediaAdapter",
    "MoveClipIntent",
    "ReferencePreviewPanel",
    "QtPreviewFrame",
    "RealMediaAdapter",
    "decode_preview_frame",
    "TimelineScene",
    "TrimClipEndIntent",
    "TrimClipStartIntent",
    "TimelineView",
]
