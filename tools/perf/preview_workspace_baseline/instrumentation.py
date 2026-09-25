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

from PySide6.QtCore import QEvent, QObject

import movix.ui.qt.preview_panel as _preview_panel
import movix.ui.qt.real_media as _real_media

from movix.app import VisualStatus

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
    "set_av_preview_state": "panel_state",
    "_create_preview_source_pixmap": "source_pixmap",
    "_scale_preview_pixmap": "scale_pixmap",
}


class _PanelPaintProbe(QObject):
    """Timestamp label repaints on the real widget without touching it.

    The probe observes Qt paint events; it is an application-level paint
    cadence proxy, not physical scanout evidence.
    """

    def __init__(self, observation: PreviewObservation) -> None:
        super().__init__()
        self._observation = observation

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Paint:
            self._observation.record_timestamp("panel_paint", perf_counter_ns())
        return False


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
        self._paint_probe: _PanelPaintProbe | None = None
        self._paint_target: QObject | None = None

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
            "panel_state": (
                _preview_panel.ReferencePreviewPanel.set_av_preview_state
            ),
            "source_pixmap": (
                _preview_panel.ReferencePreviewPanel
                ._create_preview_source_pixmap
            ),
            "scale_pixmap": (
                _preview_panel.ReferencePreviewPanel._scale_preview_pixmap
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
            started = perf_counter_ns()
            displayed = originals["panel_frame"](panel, frame)
            observation.record_stage(
                "panel_apply_frame", perf_counter_ns() - started
            )
            if displayed:
                observation.increment("panel_frames_applied")
                observation.panel_update(
                    _request_key(frame.request), perf_counter_ns()
                )
            return displayed

        def set_av_preview_state(panel: Any, state: Any) -> None:
            # Measure the *rendered* panel, not only the app state.  A clear is
            # counted only when the panel already held the exact frame that the
            # app still reports as displayed, i.e. when the coordinator retains
            # a same-contribution stable frame while its successor demand is in
            # flight.  A clear caused by a genuinely new accepted frame or by
            # gap/error/close is not this metric.
            held = panel.qt_av_frame
            originals["panel_state"](panel, state)
            if state.visual_status is not VisualStatus.FRAME or state.frame is None:
                return
            observation.increment("panel_frame_state_samples")
            if (
                held is not None
                and held.frame == state.frame
                and panel.qt_av_frame is None
            ):
                observation.increment("panel_cleared_stable_frame")

        def source_pixmap(panel: Any, frame: Any) -> Any:
            started = perf_counter_ns()
            try:
                return originals["source_pixmap"](panel, frame)
            finally:
                observation.record_stage(
                    "panel_source_pixmap", perf_counter_ns() - started
                )

        def scale_pixmap(
            panel: Any,
            source: Any,
            target_size: Any,
            device_pixel_ratio: Any,
        ) -> Any:
            started = perf_counter_ns()
            try:
                return originals["scale_pixmap"](
                    panel, source, target_size, device_pixel_ratio
                )
            finally:
                observation.record_stage(
                    "panel_scale", perf_counter_ns() - started
                )
                try:
                    width = max(
                        1, round(target_size.width() * device_pixel_ratio)
                    )
                    height = max(
                        1, round(target_size.height() * device_pixel_ratio)
                    )
                except (AttributeError, TypeError, ValueError):
                    pass
                else:
                    observation.observe_peak(
                        "panel_target_physical_width", width
                    )
                    observation.observe_peak(
                        "panel_target_physical_height", height
                    )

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
            (
                _preview_panel.ReferencePreviewPanel,
                "set_av_preview_state",
                set_av_preview_state,
            ),
            (
                _preview_panel.ReferencePreviewPanel,
                "_create_preview_source_pixmap",
                source_pixmap,
            ),
            (
                _preview_panel.ReferencePreviewPanel,
                "_scale_preview_pixmap",
                scale_pixmap,
            ),
        ]
        for target, name, replacement in patches:
            setattr(target, name, replacement)
            self._patches.append((target, name))

    def attach_panel(self, panel: Any) -> None:
        """Install the paint-cadence probe on the live preview label.

        Called after the real window exists. ``uninstall`` removes it, so a
        closed observation cannot keep observing a dead widget.
        """

        if self._paint_probe is not None:
            return
        label = getattr(panel, "_preview_label", None)
        if label is None:
            return
        probe = _PanelPaintProbe(self._observation)
        label.installEventFilter(probe)
        self._paint_probe = probe
        self._paint_target = label

    def uninstall(self) -> None:
        if self._paint_probe is not None:
            target = self._paint_target
            if target is not None:
                try:
                    target.removeEventFilter(self._paint_probe)
                except RuntimeError:
                    # The watched C++ widget was already destroyed; the
                    # filter dies with it and nothing needs to be removed.
                    pass
            self._paint_probe = None
            self._paint_target = None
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
