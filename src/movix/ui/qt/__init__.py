"""Qt renderers for Movix UI ViewModels."""

try:
    from movix.ui import MoveClipIntent, TrimClipEndIntent, TrimClipStartIntent

    from .audio_playback import (
        PyAVAudioDecoderAdapter,
        QtAudioDeviceAdapter,
        QtAudioFormatAttempt,
        QtAudioFormatSelection,
        select_qt_audio_output_format,
    )
    from .av_preview_controller import QtAVPreviewController
    from .export_controller import QtExportController
    from .export_panel import ExportPanel
    from .fake_media import FakeMediaAdapter
    from .preview_panel import ReferencePreviewPanel
    from .real_media import (
        PyAVVideoDecoderAdapter,
        QtAVPreviewFrame,
        QtPreviewFrame,
        RealMediaAdapter,
        decode_preview_frame,
    )
    from .timeline_scene import TimelineScene
    from .timeline_view import TimelineView
    from .product_shell import WorkspaceWindow
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

__all__ = [
    "FakeMediaAdapter",
    "ExportPanel",
    "MoveClipIntent",
    "PyAVAudioDecoderAdapter",
    "PyAVVideoDecoderAdapter",
    "QtAVPreviewFrame",
    "QtAVPreviewController",
    "QtExportController",
    "QtAudioDeviceAdapter",
    "QtAudioFormatAttempt",
    "QtAudioFormatSelection",
    "ReferencePreviewPanel",
    "QtPreviewFrame",
    "RealMediaAdapter",
    "decode_preview_frame",
    "TimelineScene",
    "TrimClipEndIntent",
    "TrimClipStartIntent",
    "TimelineView",
    "WorkspaceWindow",
    "select_qt_audio_output_format",
]
