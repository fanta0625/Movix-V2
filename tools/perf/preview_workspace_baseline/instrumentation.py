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
from time import perf_counter_ns
from types import TracebackType
from typing import Any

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
#
# Decode now runs inside the Rust video executor, so the only observable
# Python boundaries are the bridge's request/accept entry points, the QImage
# conversion, and the panel presentation.
_ORIGINAL_FOR_ATTRIBUTE = {
    "_build_qt_frame": "qimage",
    "_apply_display_transform": "transform",
    "request": "request",
    "prefetch": "prefetch",
    "prewarm": "prewarm",
    "_accepts": "accepts",
    "set_av_preview_frame": "panel_frame",
}


class PreviewChainInstrumentation(AbstractContextManager):
    """Install/remove the measurement wrappers around the Preview chain."""

    def __init__(self, observation: PreviewObservation) -> None:
        if not isinstance(observation, PreviewObservation):
            raise TypeError("observation must be a PreviewObservation")
        self._observation = observation
        self._originals: dict[str, Any] = {}
        self._patches: list[tuple[Any, str]] = []
        self._seen_sessions: dict[int, int] = {}
        self._seen_promotions: dict[int, int] = {}
        self._seen_yields: dict[int, int] = {}

    @property
    def observation(self) -> PreviewObservation:
        return self._observation

    def install(self) -> None:
        if self._patches:
            raise RuntimeError("instrumentation is already installed")
        observation = self._observation
        originals = {
            "qimage": _real_media._build_qt_frame,
            "transform": _real_media._apply_display_transform,
            "request": _real_media.PyAVVideoDecoderAdapter.request,
            "prefetch": _real_media.PyAVVideoDecoderAdapter.prefetch,
            "prewarm": _real_media.PyAVVideoDecoderAdapter.prewarm,
            "accepts": _real_media.PyAVVideoDecoderAdapter._accepts,
            "panel_frame": (
                _preview_panel.ReferencePreviewPanel.set_av_preview_frame
            ),
        }
        self._originals = originals

        def qimage(preview_request: Any, delivery: Any) -> Any:
            started = perf_counter_ns()
            try:
                return originals["qimage"](preview_request, delivery)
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

        def request(adapter: Any, preview_request: Any, *args: Any, **kwargs: Any) -> None:
            superseded = adapter._has_live_request
            previous_serial = adapter._latest_serial
            originals["request"](adapter, preview_request, *args, **kwargs)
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
            # The Rust executor owns sessions internally; read its diagnostic
            # counter delta so the report still shows physical session churn.
            current = int(adapter.sessions_opened)
            previous = self._seen_sessions.get(id(adapter), 0)
            if current > previous:
                observation.increment("sessions_opened", current - previous)
                self._seen_sessions[id(adapter)] = current
            promotions = int(adapter.promoted_prewarms)
            seen_promotions = self._seen_promotions.get(id(adapter), 0)
            if promotions > seen_promotions:
                observation.increment(
                    "prewarm_promotions", promotions - seen_promotions
                )
                self._seen_promotions[id(adapter)] = promotions
            yields = int(adapter.yielded_speculatives)
            seen_yields = self._seen_yields.get(id(adapter), 0)
            if yields > seen_yields:
                observation.increment(
                    "speculative_yields", yields - seen_yields
                )
                self._seen_yields[id(adapter)] = yields
            return accepted

        def prefetch(adapter: Any, preview_request: Any, *args: Any, **kwargs: Any) -> None:
            originals["prefetch"](adapter, preview_request, *args, **kwargs)
            observation.increment("video_prefetches")

        def prewarm(adapter: Any, preview_request: Any, *args: Any, **kwargs: Any) -> None:
            originals["prewarm"](adapter, preview_request, *args, **kwargs)
            # Only a set target is a submission; clearing (None) is not.
            if preview_request is not None:
                observation.increment("video_prewarms")

        def set_av_preview_frame(panel: Any, frame: Any) -> bool:
            displayed = originals["panel_frame"](panel, frame)
            if displayed:
                observation.panel_update(
                    _request_key(frame.request), perf_counter_ns()
                )
            return displayed

        patches = [
            (_real_media, "_build_qt_frame", qimage),
            (_real_media, "_apply_display_transform", transform),
            (_real_media.PyAVVideoDecoderAdapter, "request", request),
            (_real_media.PyAVVideoDecoderAdapter, "prefetch", prefetch),
            (_real_media.PyAVVideoDecoderAdapter, "prewarm", prewarm),
            (_real_media.PyAVVideoDecoderAdapter, "_accepts", accepts),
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
