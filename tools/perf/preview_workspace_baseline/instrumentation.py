"""Opt-in instrumentation of the production Preview chain for measurement.

The instrumentation is analysis-only: it wraps existing production callables
at their owner boundaries, records monotonic durations into a
:class:`~sampling.PreviewObservation`, and restores every wrapped attribute on
exit. It never changes playback state, never schedules work and never writes
product diagnostics. It is installed only by the opt-in ``tools/perf``
baseline, never by the product.

Wrappers close over the original callables directly, and no wrapper is bound
into a Qt signal connection, so uninstalling during a live runtime cannot
break the product.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
import threading
from time import perf_counter_ns
from types import TracebackType
from typing import Any

import movix.media.preview_video as _preview_video
import movix.ui.qt.preview_panel as _preview_panel
import movix.ui.qt.real_media as _real_media

from sampling import PreviewObservation


def _request_key(request: Any) -> tuple:
    """Stable identity of one accepted request for panel attribution."""

    return (
        request.generation,
        str(request.clip_id),
        request.timeline_time.to_fraction(),
    )


# Patch attribute name -> key of the captured original callable.
_ORIGINAL_FOR_ATTRIBUTE = {
    "open_preview_video_session": "open_session",
    "decode_at": "decode_at",
    "_video_frame_to_qimage": "qimage",
    "_apply_display_transform": "transform",
    "request": "request",
    "prefetch": "prefetch",
    "_process_prefetch": "process_prefetch",
    "_accepts": "accepts",
    "_process": "process",
    "set_av_preview_frame": "panel_frame",
}


class PreviewChainInstrumentation(AbstractContextManager):
    """Install/remove the measurement wrappers around the Preview chain."""

    def __init__(self, observation: PreviewObservation) -> None:
        if not isinstance(observation, PreviewObservation):
            raise TypeError("observation must be a PreviewObservation")
        self._observation = observation
        self._tls = threading.local()
        self._originals: dict[str, Any] = {}
        self._patches: list[tuple[Any, str]] = []

    @property
    def observation(self) -> PreviewObservation:
        return self._observation

    @property
    def _serial(self) -> int | None:
        return getattr(self._tls, "serial", None)

    def install(self) -> None:
        if self._patches:
            raise RuntimeError("instrumentation is already installed")
        observation = self._observation
        originals = {
            "open_session": _real_media.open_preview_video_session,
            "decode_at": _preview_video.PreviewVideoSession.decode_at,
            "qimage": _real_media._video_frame_to_qimage,
            "transform": _real_media._apply_display_transform,
            "request": _real_media.PyAVVideoDecoderAdapter.request,
            "prefetch": _real_media.PyAVVideoDecoderAdapter.prefetch,
            "process_prefetch": (
                _real_media._PreviewVideoDecodeThread._process_prefetch
            ),
            "accepts": _real_media.PyAVVideoDecoderAdapter._accepts,
            "process": _real_media._PreviewVideoDecodeThread._process,
            "panel_frame": (
                _preview_panel.ReferencePreviewPanel.set_av_preview_frame
            ),
        }
        self._originals = originals

        def open_session(*args: Any, **kwargs: Any) -> Any:
            started = perf_counter_ns()
            try:
                return originals["open_session"](*args, **kwargs)
            finally:
                observation.record_stage(
                    "session_open", perf_counter_ns() - started
                )
                observation.increment("sessions_opened")

        def decode_at(
            session: Any,
            source_time: Any,
            *,
            generation: int,
            cancelled: Any = None,
        ) -> Any:
            started = perf_counter_ns()
            serial = self._serial
            try:
                result = originals["decode_at"](
                    session,
                    source_time,
                    generation=generation,
                    cancelled=cancelled,
                )
            except _preview_video.PreviewVideoDecodeCancelled:
                observation.increment("decode_cancelled")
                if serial is not None:
                    observation.outcome(serial, "cancelled")
                raise
            finally:
                observation.record_stage(
                    "decode_at", perf_counter_ns() - started
                )
            if serial is not None:
                observation.decode_done(serial, perf_counter_ns())
            return result

        def qimage(frame: Any) -> Any:
            started = perf_counter_ns()
            try:
                return originals["qimage"](frame)
            finally:
                observation.record_stage(
                    "qimage_convert", perf_counter_ns() - started
                )

        def transform(image: Any, display_transform: Any) -> Any:
            started = perf_counter_ns()
            try:
                return originals["transform"](image, display_transform)
            finally:
                observation.record_stage(
                    "display_transform", perf_counter_ns() - started
                )

        def request(adapter: Any, preview_request: Any) -> None:
            superseded = adapter._has_live_request
            previous_serial = adapter._latest_serial
            originals["request"](adapter, preview_request)
            serial = adapter._latest_serial
            if serial == previous_serial:
                # The adapter deduplicated a repeated live request; it is not
                # a new submission and must not be classified as a replacement.
                observation.increment("video_requests_deduplicated")
                return
            observation.submit(
                serial,
                perf_counter_ns(),
                superseded_at_submit=superseded,
            )
            observation.register_request_key(
                serial, _request_key(preview_request)
            )
            observation.increment("video_requests")
            if superseded:
                observation.increment("video_request_replaced")
                observation.outcome(previous_serial, "replaced")

        def accepts(adapter: Any, serial: int) -> bool:
            accepted = originals["accepts"](adapter, serial)
            if accepted:
                observation.increment("accepted_deliveries")
                observation.accept(serial, perf_counter_ns())
            elif adapter._has_live_request and not adapter._closed:
                observation.increment("stale_delivery_rejected")
            return accepted

        def process(adapter: Any, preview_request: Any, serial: int) -> None:
            self._tls.serial = serial
            observation.increment("worker_starts")
            observation.worker_start(serial, perf_counter_ns())
            try:
                originals["process"](adapter, preview_request, serial)
            finally:
                self._tls.serial = None

        def prefetch(adapter: Any, preview_request: Any) -> None:
            originals["prefetch"](adapter, preview_request)
            observation.increment("video_prefetches")

        def process_prefetch(thread: Any, preview_request: Any, serial: int) -> None:
            self._tls.serial = serial
            started = perf_counter_ns()
            try:
                originals["process_prefetch"](
                    thread, preview_request, serial
                )
            finally:
                self._tls.serial = None
                observation.record_stage(
                    "prefetch_decode", perf_counter_ns() - started
                )

        def set_av_preview_frame(panel: Any, frame: Any) -> bool:
            displayed = originals["panel_frame"](panel, frame)
            if displayed:
                observation.panel_update(
                    _request_key(frame.request), perf_counter_ns()
                )
            return displayed

        patches = [
            (_real_media, "open_preview_video_session", open_session),
            (_preview_video.PreviewVideoSession, "decode_at", decode_at),
            (_real_media, "_video_frame_to_qimage", qimage),
            (_real_media, "_apply_display_transform", transform),
            (_real_media.PyAVVideoDecoderAdapter, "request", request),
            (_real_media.PyAVVideoDecoderAdapter, "prefetch", prefetch),
            (
                _real_media._PreviewVideoDecodeThread,
                "_process_prefetch",
                process_prefetch,
            ),
            (_real_media.PyAVVideoDecoderAdapter, "_accepts", accepts),
            (_real_media._PreviewVideoDecodeThread, "_process", process),
            (
                _preview_panel.ReferencePreviewPanel,
                "set_av_preview_frame",
                set_av_preview_frame,
            ),
        ]
        for target, name, replacement in patches:
            setattr(target, name, replacement)
            self._patches.append((target, name))

    def uninstall(self) -> None:
        if not self._patches:
            return
        for target, name in reversed(self._patches):
            setattr(target, name, self._originals[_ORIGINAL_FOR_ATTRIBUTE[name]])
        self._patches = []
        self._originals = {}

    def __enter__(self) -> "PreviewChainInstrumentation":
        self.install()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.uninstall()


__all__ = ["PreviewChainInstrumentation"]
