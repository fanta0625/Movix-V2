from __future__ import annotations

try:
    from PySide6.QtCore import QObject, QTimer, Signal
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.program import ProgramExecutionWindowVideoSample
from movix.ui import (
    PreviewError,
    PreviewErrorKind,
    PreviewFrame,
    PreviewRequest,
)


class FakeMediaAdapter(QObject):
    """Asynchronous fake frame source for the v0.8.2 reference shell."""

    request_started = Signal(object)
    frame_ready = Signal(object)
    error_ready = Signal(object)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        auto_complete: bool = True,
        auto_error: bool = False,
        delay_ms: int = 10,
    ) -> None:
        super().__init__(parent)
        if isinstance(delay_ms, bool) or not isinstance(delay_ms, int) or delay_ms < 0:
            raise ValueError("delay_ms must be a non-negative integer")
        self._auto_complete = auto_complete
        self._auto_error = auto_error
        self._delay_ms = delay_ms
        self._requests: list[PreviewRequest] = []
        self._closed = False

    @property
    def requests(self) -> tuple[PreviewRequest, ...]:
        return tuple(self._requests)

    @property
    def latest_request(self) -> PreviewRequest | None:
        if not self._requests:
            return None
        return self._requests[-1]

    def request(
        self,
        request: PreviewRequest,
        *,
        window_sample: ProgramExecutionWindowVideoSample,
    ) -> None:
        if not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest")
        if not isinstance(window_sample, ProgramExecutionWindowVideoSample):
            raise TypeError(
                "window_sample must be a ProgramExecutionWindowVideoSample"
            )
        if self._closed:
            raise RuntimeError("fake media adapter is closed")
        if self.latest_request == request:
            return
        self._requests.append(request)
        self.request_started.emit(request)
        if self._auto_error:
            QTimer.singleShot(
                self._delay_ms,
                lambda: self.fail(
                    request=request,
                    message="Fake error requested by the reference preview shell",
                ),
            )
        elif self._auto_complete:
            QTimer.singleShot(self._delay_ms, lambda: self.succeed(request))

    def succeed(self, request: PreviewRequest | None = None) -> None:
        if self._closed:
            return
        resolved = request or self.latest_request
        if resolved is None:
            raise RuntimeError("no fake media request is available")
        self.frame_ready.emit(
            PreviewFrame(
                generation=resolved.generation,
                clip_id=resolved.clip_id,
                label=_frame_label(resolved),
            )
        )

    def fail(
        self,
        *,
        request: PreviewRequest | None = None,
        code: str = "fake_media_error",
        message: str = "Fake media adapter rejected the request",
    ) -> None:
        if self._closed:
            return
        resolved = request or self.latest_request
        if resolved is None:
            raise RuntimeError("no fake media request is available")
        self.error_ready.emit(
            PreviewError(
                generation=resolved.generation,
                kind=PreviewErrorKind.MEDIA,
                code=code,
                message=message,
            )
        )

    def clear(self) -> None:
        self._requests.clear()

    def close(self) -> None:
        self._closed = True
        self.clear()


def _frame_label(request: PreviewRequest) -> str:
    source_frame = "unknown" if request.source_frame is None else str(request.source_frame)
    return (
        f"FAKE FRAME  clip={request.clip_id}  asset={request.asset_id}  "
        f"stream={request.stream_id}  source_frame={source_frame}"
    )


__all__ = ["FakeMediaAdapter"]
