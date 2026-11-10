from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
from threading import Condition
import os

try:
    from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot
    from PySide6.QtGui import QImage
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install the desktop preview extra with "
            "python -m pip install -e \".[desktop-preview]\"."
        ) from error
    raise

from movix.core import (
    CaptionFont,
    ConformPolicy,
    EntityId,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    StreamKind,
    Time,
    TimeRange,
)
from movix.program import (
    ProgramExecutionWindowVideoSample,
    ProgramSourceKey,
)
from movix.app import (
    AVPreviewFrame,
    DecodeSourceDecision,
    DecodeSourceKind,
    DecodeStreamFacts,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackWorkerFinished,
    PlaybackWorkerKind,
    PreviewDecodeSource,
    PreviewFrameIdentity,
    PreviewFrameStage,
    RuntimeDecodeBinding,
    RuntimeDecodeSourceResolver,
    preview_display_raster_size,
    preview_frame_ledger,
)
from movix.media import (
    CaptionPaint,
    DecodedVideoFrame,
    MediaError,
    compose_program_canvas_layers,
    encode_native_color_grade,
    local_media_path,
    encode_native_effect,
    encode_native_lut,
    interactive_decode_priority,
    paint_caption_on_canvas,
    resolve_caption_font_for_preview,
)
from movix.media._native import load_native_module
from movix.ui import (
    PreviewCaptionRequest,
    PreviewFrame,
    PreviewLayerRequest,
    PreviewRequest,
)


_CLOSE_TIMEOUT_MS = 5_000
_DEFAULT_FORWARD_WINDOW = Time(1, 1)
"""Largest forward PTS gap decoded sequentially before an explicit seek."""

_MAX_RETAINED_REQUESTS = 8
"""Bound on the bridge's delivery-identity map (one authoritative + lookahead)."""

# A worker that does not stop within the bounded join is detached here so the
# Qt runtime never destroys a running QThread.  It removes itself once it
# finally returns; this is recovery bookkeeping, not a second decode route.
_DETACHED_VIDEO_THREADS: set[QThread] = set()


@dataclass(frozen=True, slots=True)
class QtPreviewFrame:
    """Qt-private decoded image payload for one exact preview request."""

    generation: int
    clip_id: EntityId
    image: QImage
    presentation_time: Time
    source_frame: int | None
    media_path: Path

    def to_preview_frame(self) -> PreviewFrame:
        source_frame = "unknown" if self.source_frame is None else str(self.source_frame)
        return PreviewFrame(
            generation=self.generation,
            clip_id=self.clip_id,
            label=_preview_frame_label(
                self.clip_id,
                self.source_frame,
                self.presentation_time,
            ),
        )


class _MediaDecodeError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class QtPreviewCaptionPaint:
    """Reliability record of the caption burned into one Program frame.

    The pixels themselves were produced by the single shared native caption
    stage; this record only says whether they are a reliable caption result for
    the requested main Caption Track.  ``reason`` is empty exactly when the
    paint is reliable.  A ``restricted`` record must never be presented as a
    reliable Program frame.
    """

    track_id: EntityId
    cue_id: EntityId
    requested_family: str
    painted_family: str
    missing_glyphs: tuple[int, ...]
    restricted: bool
    painted: bool
    reason: str

    def __post_init__(self) -> None:
        if not isinstance(self.track_id, str) or not self.track_id:
            raise ValueError("track_id must be a non-empty EntityId")
        if not isinstance(self.cue_id, str) or not self.cue_id:
            raise ValueError("cue_id must be a non-empty EntityId")
        if (
            not isinstance(self.requested_family, str)
            or not self.requested_family
        ):
            raise ValueError("requested_family must be a non-empty family name")
        if not isinstance(self.painted_family, str):
            raise TypeError("painted_family must be a string")
        if not isinstance(self.missing_glyphs, tuple) or any(
            isinstance(value, bool) or not isinstance(value, int)
            for value in self.missing_glyphs
        ):
            raise TypeError("missing_glyphs must be a tuple of code points")
        if not isinstance(self.restricted, bool) or not isinstance(
            self.painted, bool
        ):
            raise TypeError("restricted and painted must be booleans")
        if not isinstance(self.reason, str):
            raise TypeError("reason must be a string")
        if self.restricted == (self.reason == ""):
            raise ValueError(
                "a restricted caption record must carry a reason and a "
                "reliable record must not"
            )


CAPTION_REASON_FONT_UNAVAILABLE = "font_unavailable"
"""The requested family is not installed; a substitute family was used."""

CAPTION_REASON_MISSING_GLYPHS = "missing_glyphs"
"""The selected face cannot draw every requested character."""

CAPTION_REASON_FALLBACK_REFUSED = "fallback_refused"
"""The demand forbade a restricted paint, so no caption pixels were produced."""

CAPTION_REASON_CANVAS_MISMATCH = "canvas_mismatch"
"""The native payload is not the display raster the caption stage expects."""

CAPTION_REASON_PAINT_FAILED = "paint_failed"
"""The shared stage rejected this cue; the Program frame stays unpainted."""


GRAPHICS_REASON_FONT_UNAVAILABLE = "graphics_font_unavailable"
"""A requested Title/Lower Third family is not installed."""

GRAPHICS_REASON_MISSING_GLYPHS = "graphics_missing_glyphs"
"""A selected face cannot draw every requested Title/Lower Third character."""

GRAPHICS_REASON_PAINT_FAILED = "graphics_paint_failed"
"""The shared graphics stage rejected this frame."""


@dataclass(frozen=True, slots=True)
class QtPreviewGraphicsPaint:
    """Reliability record of the Title/Graphics painted into one Program frame.

    The pixels were produced by the single shared native graphics stage; this
    record only says whether they are a reliable graphics result. ``reason`` is
    empty exactly when the paint is reliable, and a ``restricted`` record must
    never be presented as a reliable Program frame.
    """

    object_ids: tuple[EntityId, ...]
    requested_families: tuple[str, ...]
    painted_families: tuple[str, ...]
    missing_glyphs: tuple[int, ...]
    restricted: bool
    painted: bool
    reason: str

    def __post_init__(self) -> None:
        for name in (
            "object_ids",
            "requested_families",
            "painted_families",
            "missing_glyphs",
        ):
            value = getattr(self, name)
            if not isinstance(value, tuple):
                raise TypeError(f"{name} must be a tuple")
        if not isinstance(self.restricted, bool) or not isinstance(
            self.painted, bool
        ):
            raise TypeError("restricted and painted must be booleans")
        if not isinstance(self.reason, str):
            raise TypeError("reason must be a string")
        if self.restricted == (self.reason == ""):
            raise ValueError(
                "a restricted graphics record must carry a reason and a "
                "reliable record must not"
            )


@dataclass(frozen=True, slots=True)
class QtAVPreviewFrame:
    """One decoded Qt image paired with its app Timeline presentation value."""

    request: PreviewRequest
    frame: AVPreviewFrame
    image: QImage
    source_presentation_time: Time
    source_frame: int | None
    # A decoded frame names its physical media file; a Program canvas frame has
    # no media source at all and stays `None`.
    media_path: Path | None
    caption: QtPreviewCaptionPaint | None = None
    graphics: QtPreviewGraphicsPaint | None = None
    # The raster buffer this image reads from. ``QImage`` can wrap an existing
    # buffer without copying, so the accepted frame keeps the buffer alive next
    # to the image instead of paying a second full-frame copy per Preview frame.
    raster: object | None = None


@dataclass(frozen=True, slots=True)
class _VideoFrameDelivery:
    """Internal frame delivery carrying the request serial for acceptance."""

    frame: QtAVPreviewFrame
    serial: int


@dataclass(frozen=True, slots=True)
class _PlaybackVideoFailure:
    request: PreviewRequest
    serial: int
    error: PlaybackError


@dataclass(frozen=True, slots=True)
class _FinishedVideoRequest:
    request: PreviewRequest
    serial: int
    cancelled: bool


class _VideoDecodeSignals(QObject):
    frame_ready = Signal(object)
    error_ready = Signal(object)
    finished = Signal(object)


class _PreviewVideoDecodeThread(QThread):
    """Thin bridge from Program window demands to the Rust video executor.

    The executor owns source-session reuse, the latest-wins authoritative task,
    the bounded speculative slot and promotion, and cancellation.  This thread
    forwards demands, maps completed deliveries back to their request identity,
    converts RGB24 to QImage, and emits the existing signals.

    The costly part of a demand -- resolving the physical decode source
    (proxy verification, metadata, stat, checksum), building the native demand
    value and handing it to the executor -- runs on *this* thread.  The GUI
    thread only publishes an immutable :class:`PreviewRequest` snapshot into a
    bounded latest-wins mailbox and wakes the reader.  Speculative demands
    (same-source lookahead and the cross-source cut prewarm) keep their encoded
    native value here, so the exact Program demand that follows them is
    submitted without resolving or encoding anything twice.  A demand whose
    identity was never prepared is encoded when it is applied, never on the
    GUI thread.
    """

    # Fallback wakeup of the reader loop.  Deliveries and published snapshots
    # wake it directly, so this only bounds a missed notification instead of
    # pacing the pipeline.
    _WAIT_SLICE_MS = 50.0

    def __init__(
        self,
        signals: _VideoDecodeSignals,
        forward_window: Time,
        parent: QObject | None = None,
        *,
        decode_source_resolver: RuntimeDecodeSourceResolver | None = None,
    ) -> None:
        super().__init__(parent)
        self._signals = signals
        self._forward_window = forward_window
        self._condition = Condition()
        self._executor = None
        self._module = None
        self._executor_error: Exception | None = None
        self._requests: dict[int, PreviewRequest] = {}
        self._request_epochs: dict[int, int] = {}
        # Physical decode provenance of one in-flight demand, bounded exactly
        # like the request identities it belongs to. It never enters the
        # Project; the proxy policy uses it to attribute measured deliveries.
        self._request_decode_sources: dict[
            int, tuple[PreviewDecodeSource, ...]
        ] = {}
        self._decode_source_resolver = decode_source_resolver
        self._decode_source_facts: dict[
            tuple[str, int], DecodeStreamFacts
        ] = {}
        self._latest_serial = 0
        self._promotions = 0
        self._closed = False
        # One interactive priority lease per authoritative request that is
        # still being decoded. It tells every background media decoder (the
        # physical verification scan, Timeline prefetch) to defer while the
        # frame the user is watching is being produced.
        self._leases: dict[int, object] = {}
        # Bounded latest-wins mailbox: at most one pending snapshot per kind
        # (authoritative demand, same-source lookahead, cut prewarm).  A newer
        # snapshot of a kind replaces the older one instead of queueing behind
        # it, so the GUI can never build an unbounded backlog.
        self._pending: dict[str, tuple[int, object, int | None]] = {}
        self._pending_seq = 0
        self._lane_versions: dict[str, int] = {}
        self._cancelled_generation = -1
        # Encoded native value of the speculative demands this thread already
        # handed to the executor, keyed by its kind.  Reusing it for the exact
        # Program demand it prepares removes the duplicate decode-source
        # resolution of one frame and keeps the prepared-frame handoff
        # synchronous at the agent boundary.
        self._prepared: dict[
            str, tuple[object, int, object, tuple[PreviewDecodeSource, ...]]
        ] = {}

    def submit(
        self,
        request: PreviewRequest,
        serial: int,
    ) -> None:
        """Submit one authoritative demand.

        The request identity is registered synchronously (a delivery can only
        be accepted for a registered serial), then either the prepared native
        value of this exact demand is submitted immediately or the snapshot is
        published for this thread to resolve and encode.
        """

        if not self._retain_request(serial, request):
            # A demand this worker refuses (a closed worker or a generation that
            # was already cancelled) is a terminal non-frame outcome: the
            # executor owns no task for it, so the bridge must be told instead
            # of keeping it as a live request that would swallow the next
            # value-identical demand as a duplicate.
            self._finish_refused(request, serial)
            return
        failure = _frame_layers_failure(request)
        if failure is not None:
            self._defer_failure(request, serial, failure)
            return
        prepared = self._take_prepared(request)
        if prepared is not None:
            self._submit_encoded(request, serial, *prepared)
            return
        self._publish("demand", request, serial)

    def _submit_encoded(
        self,
        request: PreviewRequest,
        serial: int,
        demand: object,
        sources: tuple[PreviewDecodeSource, ...],
    ) -> None:
        """Submit an already encoded demand for this exact request identity."""

        try:
            executor = self._ensure_executor()
        except Exception as error:  # library failures are media failures
            self._defer_failure(request, serial, _decode_error(error))
            return
        with self._condition:
            if self._closed or serial != self._latest_serial:
                return
            cancelled_generation = (
                request.generation <= self._cancelled_generation
            )
            if not cancelled_generation:
                self._retain_decode_sources(serial, sources)
                self._take_lease(serial)
                self._release_superseded_leases(serial)
        if cancelled_generation:
            # The generation this demand belongs to is already over, so nothing
            # was submitted. Report the terminal outcome for the *latest* serial
            # so no pending request can outlive its cancelled generation.
            self._finish_refused(request, serial)
            return
        with self._condition:
            if self._closed or serial != self._latest_serial:
                return
            try:
                ready = executor.submit(demand, serial)
            except BaseException:
                self._drop_lease(serial)
                raise
        if ready is not None:
            # Authority is established by Rust before an exact prepared frame
            # leaves its private slot. Deliver it in this call so the owner can
            # publish FRAME directly, without an artificial LOADING event turn.
            self._handle_delivery(ready)
            completed = self._take_request(serial)
            if completed is not None:
                self._signals.finished.emit(
                    _FinishedVideoRequest(
                        request=completed, serial=serial, cancelled=False,
                    )
                )

    def _submit_async(
        self,
        executor: object,
        request: PreviewRequest,
        serial: int,
    ) -> None:
        """Resolve, encode and submit one published demand on this thread."""

        with self._condition:
            if self._closed or serial != self._latest_serial:
                # A newer demand (or a cancel/close) already revoked this one.
                return
        try:
            demand, sources = self._encode(request)
        except MediaError as error:
            self._emit_failure(
                request,
                serial,
                _MediaDecodeError(error.code, error.message),
            )
            return
        except Exception as error:  # decoder/library failures are media ones
            self._emit_failure(request, serial, _decode_error(error))
            return
        with self._condition:
            if self._closed or serial != self._latest_serial:
                return
            cancelled_generation = (
                request.generation <= self._cancelled_generation
            )
            if not cancelled_generation:
                self._retain_decode_sources(serial, sources)
                self._take_lease(serial)
                self._release_superseded_leases(serial)
        if cancelled_generation:
            self._finish_refused(request, serial)
            return
        with self._condition:
            if self._closed or serial != self._latest_serial:
                return
            try:
                ready = executor.submit(demand, serial)
            except BaseException:
                self._drop_lease(serial)
                raise
        if ready is not None:
            try:
                self._handle_delivery(ready)
            except Exception as error:  # image failures on the ready path
                self._emit_failure(
                    request, serial, _decode_error(error)
                )
                return
            completed = self._take_request(serial)
            if completed is not None:
                self._signals.finished.emit(
                    _FinishedVideoRequest(
                        request=completed, serial=serial, cancelled=False,
                    )
                )

    def _publish(
        self,
        kind: str,
        request: object,
        serial: int | None,
    ) -> None:
        """Publish one immutable snapshot for this thread (latest wins)."""

        with self._condition:
            if self._closed:
                return
            self._pending_seq += 1
            self._lane_versions[kind] = self._pending_seq
            self._pending[kind] = (self._pending_seq, request, serial)
            executor = self._executor
        self._wake(executor)

    @staticmethod
    def _wake(executor: object | None) -> None:
        """End the reader's bounded wait so it sees the new snapshot."""

        if executor is None:
            return
        wake = getattr(executor, "wake", None)
        if wake is None:
            return
        try:
            wake()
        except Exception:  # pragma: no cover - a wakeup is best effort
            return

    def _drain_pending(self, executor: object) -> None:
        """Apply every published snapshot in publish order."""

        with self._condition:
            if self._closed:
                return
            items = sorted(self._pending.items(), key=lambda item: item[1][0])
            self._pending.clear()
        for kind, (_seq, request, serial) in items:
            try:
                if kind == "demand":
                    self._submit_async(executor, request, serial)
                else:
                    self._prepare(executor, kind, request, serial, _seq)
            except Exception as error:  # never let one snapshot kill the reader
                if kind == "demand":
                    self._emit_failure(request, serial, _decode_error(error))
                continue

    def _prepare(
        self,
        executor: object,
        kind: str,
        request: object,
        serial: int | None,
        version: int,
    ) -> None:
        """Encode one speculative demand (or window) for the matching demand.

        A prewarm is a single cut target; a lookahead is the bounded window of
        future same-source demands. Both keep their encoded native value so the
        exact Program demand that follows costs no second resolution, and both
        are replaced as a whole on the next snapshot.
        """

        if kind == "lookahead":
            requests = tuple(request)  # type: ignore[arg-type]
            with self._condition:
                if (
                    self._closed
                    or serial != self._latest_serial
                    or self._lane_versions.get(kind) != version
                ):
                    return
            prepared: list[
                tuple[object, int, object, tuple[PreviewDecodeSource, ...]]
            ] = []
            demands: list[object] = []
            for entry in requests:
                if _frame_layers_failure(entry) is not None:
                    continue
                try:
                    demand, sources = self._encode(entry)
                except Exception:
                    continue
                prepared.append(
                    (
                        entry,
                        self._decode_source_epoch_locked(),
                        demand,
                        sources,
                    )
                )
                demands.append(demand)
            with self._condition:
                if (
                    self._closed
                    or serial != self._latest_serial
                    or self._lane_versions.get(kind) != version
                ):
                    return
                self._prepared[kind] = prepared
                executor.prefetch(demands, serial)
            return
        with self._condition:
            if (
                self._closed
                or self._lane_versions.get(kind) != version
            ):
                return
        if _frame_layers_failure(request) is not None:
            return
        try:
            demand, sources = self._encode(request)
        except Exception:
            return
        with self._condition:
            if (
                self._closed
                or self._lane_versions.get(kind) != version
            ):
                return
            self._prepared[kind] = (
                request,
                self._decode_source_epoch_locked(),
                demand,
                sources,
            )
            executor.prewarm(demand)

    def _encode(
        self,
        request: PreviewRequest,
    ) -> tuple[object, tuple[PreviewDecodeSource, ...]]:
        """Encode one demand and return its physical decode provenance."""

        sources: list[PreviewDecodeSource] = []
        demand = self._demand(
            request,
            on_decode_sources=lambda values: sources.append(values),
        )
        collected = sources[0] if sources else ()
        return demand, tuple(collected)

    def _take_prepared(
        self,
        request: PreviewRequest,
    ) -> tuple[object, tuple[PreviewDecodeSource, ...]] | None:
        """Take the encoded value of exactly this demand, if it is prepared."""

        with self._condition:
            if self._closed:
                return None
            epoch = self._decode_source_epoch_locked()
            entry = self._prepared.get("prewarm")
            if entry is not None:
                prepared_request, prepared_epoch, demand, sources = entry
                if prepared_epoch != epoch:
                    # A decode-source decision changed: the prepared native
                    # value may point at another file and must not be reused.
                    del self._prepared["prewarm"]
                elif _same_demand_identity(prepared_request, request):
                    del self._prepared["prewarm"]
                    return demand, sources
            window = self._prepared.get("lookahead")
            if not window:
                return None
            kept: list[
                tuple[object, int, object, tuple[PreviewDecodeSource, ...]]
            ] = []
            found: tuple[object, tuple[PreviewDecodeSource, ...]] | None = None
            for entry in window:  # type: ignore[union-attr]
                prepared_request, prepared_epoch, demand, sources = entry
                if prepared_epoch != epoch:
                    continue
                if (
                    found is None
                    and _same_demand_identity(prepared_request, request)
                ):
                    found = (demand, sources)
                    continue
                kept.append(entry)
            if kept:
                self._prepared["lookahead"] = kept
            else:
                self._prepared.pop("lookahead", None)
            return found

    def _decode_source_epoch_locked(self) -> int:
        resolver = self._decode_source_resolver
        return 0 if resolver is None else resolver.epoch

    def submit_prepared(
        self,
        request: PreviewRequest,
        serial: int,
    ) -> None:
        if not self._retain_request(serial, request):
            self._finish_refused(request, serial)
            return
        try:
            demand = self._demand(
                request,
                on_decode_sources=lambda sources: (
                    self._retain_decode_sources(serial, sources)
                ),
            )
            executor = self._ensure_executor()
        except Exception as error:
            self._defer_failure(request, serial, _decode_error(error))
            return
        with self._condition:
            if (
                self._closed
                or serial != self._latest_serial
                or request.generation <= self._cancelled_generation
            ):
                return
            self._take_lease(serial)
            self._release_superseded_leases(serial)
            try:
                ready = executor.submit_prepared(demand, serial)
            except BaseException:
                self._drop_lease(serial)
                raise
        if ready is not None:
            self._handle_delivery(ready)
            completed = self._take_request(serial)
            if completed is not None:
                self._signals.finished.emit(
                    _FinishedVideoRequest(
                        request=completed, serial=serial, cancelled=False,
                    )
                )

    def submit_refreshed(
        self,
        request: PreviewRequest,
        serial: int,
    ) -> None:
        """Submit one demand again because its physical decode source changed.

        The Program demand value is identical, so a value-based duplicate check
        would swallow it; and any prepared native value of this identity may
        still name the *previous* decode source (a proxy that was not usable
        yet, or a cached proxy the consumer just switched off). The demand is
        therefore resolved and encoded again on this thread against the current
        answer of the single resolver.
        """

        if not self._retain_request(serial, request):
            self._finish_refused(request, serial)
            return
        failure = _frame_layers_failure(request)
        if failure is not None:
            self._defer_failure(request, serial, failure)
            return
        self._publish("demand", request, serial)

    def prefetch(
        self,
        requests: tuple[PreviewRequest, ...],
        serial: int,
    ) -> None:
        """Publish the bounded best-effort same-source future window.

        The window is resolved and encoded by this thread, so the desktop
        thread never pays a decode-source resolution for a speculative frame.
        The *replacement* is still immediate in the direction that matters: the
        slots of the targets this window replaces are invalidated before this
        call returns, so a replaced lookahead can never be promoted. An empty
        window clears it.
        """

        requests = tuple(requests)
        with self._condition:
            if self._closed or serial != self._latest_serial:
                return
            executor = self._executor
            self._lane_versions.pop("lookahead", None)
            self._pending.pop("lookahead", None)
            self._prepared.pop("lookahead", None)
            if executor is not None:
                dropper = getattr(executor, "drop_lookahead", None)
                if dropper is not None:
                    dropper()
        if any(_frame_layers_failure(request) is not None for request in requests):
            requests = tuple(
                request
                for request in requests
                if _frame_layers_failure(request) is None
            )
        if not requests:
            with self._condition:
                self._prepared.pop("lookahead", None)
                if self._closed:
                    return
                if executor is not None:
                    try:
                        executor.prefetch([], serial)
                    except Exception:  # pragma: no cover - best effort
                        pass
            return
        self._publish("lookahead", requests, serial)

    def prewarm(
        self,
        request: PreviewRequest | None,
    ) -> None:
        """Set or clear the bounded cross-source cut prewarm target.

        Unlike :meth:`prefetch` this is not tied to the latest authoritative
        serial: the cut prewarm must survive the steady authoritative frames
        until its exact demand arrives, it is replaced or it is cancelled.  The
        executor owns the bounded cache and the promotion rule.  ``None``
        clears the target immediately (it needs no resolved demand), including
        a completed slot and an in-flight scan.
        """

        with self._condition:
            if self._closed:
                return
            executor = self._executor
            self._pending.pop("prewarm", None)
            self._prepared.pop("prewarm", None)
            self._lane_versions.pop("prewarm", None)
            if executor is not None:
                try:
                    executor.prewarm(None)
                except Exception:  # pragma: no cover - best effort
                    pass
        if request is None:
            return
        if _frame_layers_failure(request) is not None:
            return
        self._publish("prewarm", request, None)

    def cancel(self, generation: int) -> None:
        # Cancel's contract is "this generation is over": every interactive lease
        # handle, published snapshot and prepared encoding must go, whether or
        # not this bridge happens to hold an executor.
        with self._condition:
            self._cancelled_generation = max(
                self._cancelled_generation, generation,
            )
            self._pending.clear()
            self._prepared.clear()
            self._lane_versions.clear()
            self._release_all_leases()
            executor = self._executor
            if not self._closed and executor is not None:
                executor.cancel(generation)

    def request_close(self) -> None:
        with self._condition:
            self._closed = True
            self._pending.clear()
            self._prepared.clear()
            executor = self._executor
        self._release_all_leases()
        if executor is not None:
            # Non-blocking: the bounded join and timeout detach stay in the
            # Qt thread so close never blocks the UI thread.
            executor.signal_close()

    def run(self) -> None:
        with self._condition:
            if self._closed:
                return
        try:
            executor = self._ensure_executor()
        except Exception:
            return
        try:
            while True:
                self._drain_pending(executor)
                delivery = _next_delivery(executor, self._WAIT_SLICE_MS)
                if delivery is not None:
                    self._handle_delivery(delivery)
                    continue
                if _executor_closed(executor):
                    break
        finally:
            self._close_executor()

    @property
    def retained_prefetch_frames(self) -> int:
        with self._condition:
            executor = self._executor
        if executor is None:
            return 0
        return int(executor.retained_speculative_frames)

    @property
    def sessions_opened(self) -> int:
        with self._condition:
            executor = self._executor
        if executor is None:
            return 0
        return int(executor.sessions_opened)

    def _executor_factory(self):
        module = load_native_module()
        fraction = self._forward_window.to_fraction()
        self._module = module
        return module.NativeVideoExecutor(
            fraction.numerator,
            fraction.denominator,
        )

    def _ensure_executor(self):
        with self._condition:
            if self._executor is not None:
                return self._executor
            if self._executor_error is not None:
                raise self._executor_error
            try:
                self._executor = self._executor_factory()
            except Exception as error:
                self._executor_error = error
                raise
            if self._closed:
                # `request_close` ran before this thread created the executor;
                # close it now so the worker never waits forever.
                self._executor.signal_close()
            return self._executor

    def _demand(
        self,
        request: PreviewRequest,
        *,
        on_decode_sources: (
            Callable[[tuple[PreviewDecodeSource, ...]], None] | None
        ) = None,
    ):
        module = self._module
        if module is None:
            module = load_native_module()
            self._module = module
        with self._condition:
            facts = dict(self._decode_source_facts)
        return encode_native_video_demand(
            module,
            request,
            decode_source_resolver=self._decode_source_resolver,
            decode_source_facts=facts,
            on_decode_sources=on_decode_sources,
        )

    @property
    def decode_source_epoch(self) -> int:
        """Runtime decode-source generation (never a Project revision)."""

        resolver = self._decode_source_resolver
        return 0 if resolver is None else resolver.epoch

    def set_decode_source_facts(
        self,
        facts: Mapping[tuple[str, int], DecodeStreamFacts] | None,
    ) -> None:
        """Replace the runtime media facts proxies are verified against."""

        with self._condition:
            self._decode_source_facts = (
                {} if facts is None else dict(facts)
            )

    @property
    def gop_cache_stats(self) -> dict[str, int]:
        """Diagnostic view of the executor-owned GOP frame cache."""

        with self._condition:
            executor = self._executor
        if executor is None:
            return {
                "hits": 0,
                "misses": 0,
                "evictions": 0,
                "refused": 0,
                "bytes": 0,
                "frames": 0,
                "seeks": 0,
            }
        return {
            "hits": int(executor.gop_cache_hits),
            "misses": int(executor.gop_cache_misses),
            "evictions": int(executor.gop_cache_evictions),
            "refused": int(executor.gop_cache_refused),
            "bytes": int(executor.gop_cache_bytes),
            "frames": int(executor.gop_cache_frames),
            "seeks": int(executor.seek_count),
        }

    @property
    def promoted_frames(self) -> int:
        """Diagnostic count of authoritative frames promoted from a prewarm."""

        return self._promotions

    @property
    def promoted_prewarms(self) -> int:
        """Diagnostic count of cut-prewarm promotions (executor-owned)."""

        with self._condition:
            executor = self._executor
        if executor is None:
            return 0
        return int(executor.promoted_prewarms)

    @property
    def yielded_speculatives(self) -> int:
        """Diagnostic count of speculative decodes yielded to an authoritative frame."""

        with self._condition:
            executor = self._executor
        if executor is None:
            return 0
        return int(executor.yielded_speculatives)

    def _handle_delivery(self, delivery: object) -> None:
        self._prune_expired_leases()
        kind = delivery.kind
        if kind == "frame":
            # Release the interactive priority lease for this serial even when
            # its request identity was already evicted: a bounded request map
            # must never pin a lease that starves every background decode.
            request = self._lookup_request(delivery.serial)
            self._drop_lease(delivery.serial)
            if request is None:
                return
            if self._is_stale_decode_source(delivery.serial):
                # A frame decoded from a source that was replaced (for example
                # the original after the proxy became ready) may never overwrite
                # the current decode source's frame.  The demand was re-submitted
                # under the new source epoch, so dropping this one is safe.
                return
            if bool(getattr(delivery, "promoted", False)):
                self._promotions += 1
            frame = _build_qt_frame(
                request,
                delivery,
                decode_sources=self._decode_sources_for(delivery.serial),
            )
            self._signals.frame_ready.emit(
                _VideoFrameDelivery(frame=frame, serial=delivery.serial)
            )
        elif kind == "error":
            request = self._lookup_request(delivery.serial)
            self._drop_lease(delivery.serial)
            if request is None:
                return
            self._signals.error_ready.emit(
                _PlaybackVideoFailure(
                    request=request,
                    serial=delivery.serial,
                    error=PlaybackError(
                        generation=request.generation,
                        device_epoch=0,
                        kind=PlaybackErrorKind.MEDIA,
                        code=delivery.code,
                        message=delivery.message,
                    ),
                )
            )
        elif kind == "finished":
            request = self._take_request(delivery.serial)
            self._drop_lease(delivery.serial)
            if request is None:
                return
            self._signals.finished.emit(
                _FinishedVideoRequest(
                    request=request,
                    serial=delivery.serial,
                    cancelled=bool(delivery.cancelled),
                )
            )

    def _is_stale_decode_source(self, serial: int) -> bool:
        """True when a *superseded* frame belongs to an older decode source.

        A decode-source change (a proxy becoming ready or stale) re-submits the
        same demand under a new serial, so a frame of the previous source is
        only dropped once that newer demand exists. Until then the frame is the
        same Program picture and is displayed normally, so a source switch never
        flashes black.
        """

        resolver = self._decode_source_resolver
        if resolver is None:
            return False
        with self._condition:
            epoch = self._request_epochs.get(serial)
            superseded = serial < self._latest_serial
        return (
            epoch is not None and epoch != resolver.epoch and superseded
        )

    def _retain_request(self, serial: int, request: PreviewRequest) -> bool:
        """Keep one bounded request identity and its matching priority lease.

        Identities and leases are bound together: evicting an identity without
        releasing its lease would leave a leaked interactive lease behind that
        every background decode owner would keep deferring to.  Returns whether
        the identity was retained, so a closed worker submits nothing.
        """

        evicted: list[int] = []
        with self._condition:
            if (
                self._closed
                or request.generation <= self._cancelled_generation
            ):
                return False
            self._latest_serial = serial
            self._requests[serial] = request
            self._request_epochs[serial] = (
                0
                if self._decode_source_resolver is None
                else self._decode_source_resolver.epoch
            )
            while len(self._requests) > _MAX_RETAINED_REQUESTS:
                oldest = min(self._requests)
                if oldest == serial:
                    break
                del self._requests[oldest]
                self._request_epochs.pop(oldest, None)
                self._request_decode_sources.pop(oldest, None)
                evicted.append(oldest)
        for stale in evicted:
            self._drop_lease(stale)
        self._prune_expired_leases()
        return True

    def _take_lease(self, serial: int) -> None:
        lease = interactive_decode_priority("preview_frame")
        released: list[object] = []
        with self._condition:
            previous = self._leases.pop(serial, None)
            if previous is not None:
                released.append(previous)
            if self._closed:
                released.append(lease)
            else:
                self._leases[serial] = lease
                # The lease map is bounded exactly like the request identities
                # it belongs to: a delivery the executor's bounded queue drops
                # must not leave an interactive lease behind forever.
                while len(self._leases) > _MAX_RETAINED_REQUESTS:
                    oldest = min(self._leases)
                    if oldest == serial:
                        break
                    released.append(self._leases.pop(oldest))
        for entry in released:
            entry.release()

    def _drop_lease(self, serial: int) -> None:
        with self._condition:
            lease = self._leases.pop(serial, None)
        if lease is not None:
            lease.release()

    def _lookup_request(self, serial: int) -> PreviewRequest | None:
        with self._condition:
            return self._requests.get(serial)

    def _take_request(self, serial: int) -> PreviewRequest | None:
        with self._condition:
            self._request_decode_sources.pop(serial, None)
            self._request_epochs.pop(serial, None)
            return self._requests.pop(serial, None)

    def _finish_refused(
        self,
        request: PreviewRequest,
        serial: int,
    ) -> None:
        """Report one authoritative demand that will never be submitted.

        A demand whose generation was already cancelled (or whose worker is
        closing) has no executor task and no delivery of its own. Leaving it as
        the bridge's *live* request would make the adapter treat the next
        value-identical demand as a duplicate and swallow it, so nothing would
        ever answer that Program frame. The terminal outcome is the same as a
        superseded demand: finished, cancelled, no frame.
        """

        if self._closed:
            return
        self._take_request(serial)
        self._drop_lease(serial)
        self._signals.finished.emit(
            _FinishedVideoRequest(
                request=request, serial=serial, cancelled=True,
            )
        )

    def _retain_decode_sources(
        self,
        serial: int,
        sources: tuple[PreviewDecodeSource, ...],
    ) -> None:
        """Bind one demand's resolved decode sources to its serial (bounded)."""

        with self._condition:
            if serial not in self._requests:
                return
            self._request_decode_sources[serial] = tuple(sources)

    def _decode_sources_for(self, serial: int) -> tuple[PreviewDecodeSource, ...]:
        with self._condition:
            return self._request_decode_sources.get(serial, ())

    def _defer_failure(
        self,
        request: PreviewRequest,
        serial: int,
        error: _MediaDecodeError,
    ) -> None:
        """Deliver a setup failure off the caller's stack.

        The demand never reached the executor, so the bridge fails this serial
        asynchronously on the next event-loop turn instead of re-entering the
        coordinator from inside its own request call.  This is the *caller*
        thread's path (a Qt timer needs that thread's event loop); the reader
        thread reports through :meth:`_emit_failure` instead.
        """

        QTimer.singleShot(
            0, lambda: self._emit_failure(request, serial, error)
        )

    def _emit_failure(
        self,
        request: PreviewRequest,
        serial: int,
        error: _MediaDecodeError,
    ) -> None:
        """Publish one typed setup failure for this serial (any thread)."""

        self._signals.error_ready.emit(
            _PlaybackVideoFailure(
                request=request,
                serial=serial,
                error=PlaybackError(
                    generation=request.generation,
                    device_epoch=0,
                    kind=PlaybackErrorKind.MEDIA,
                    code=error.code,
                    message=error.message,
                ),
            )
        )
        self._signals.finished.emit(
            _FinishedVideoRequest(
                request=request,
                serial=serial,
                cancelled=True,
            )
        )

    def _prune_expired_leases(self) -> None:
        """Drop lease handles whose gating authority already expired.

        Expiry ends the *background-decode deferral* only: the request itself is
        untouched (a slow in-flight frame is still accepted and displayed), and
        its identity stays inside the bounded request map.  This keeps the
        bridge's handle map from holding an entry forever after an expiry it did
        not observe.
        """

        with self._condition:
            expired = [
                key for key, lease in self._leases.items() if lease.expired
            ]
            leases = [self._leases.pop(key) for key in expired]
        for lease in leases:
            lease.release()

    def _release_superseded_leases(self, serial: int) -> None:
        """Keep one interactive lease: only the newest demand is being watched.

        The executor is latest-wins, so an older serial can never become the
        displayed frame.  Releasing its lease at submit time means a delivery the
        executor's bounded queue drops cannot leave a stale lease behind that
        gates every background decode step.
        """

        with self._condition:
            superseded = [key for key in self._leases if key < serial]
            leases = [self._leases.pop(key) for key in superseded]
        for lease in leases:
            lease.release()

    def _release_all_leases(self) -> None:
        with self._condition:
            leases = tuple(self._leases.values())
            self._leases.clear()
        for lease in leases:
            lease.release()

    def _close_executor(self) -> None:
        self._release_all_leases()
        with self._condition:
            executor = self._executor
        if executor is not None:
            executor.close()


class PyAVVideoDecoderAdapter(QObject):
    """Bounded one-worker bridge from PreviewRequest to app AVPreviewFrame."""

    frame_ready = Signal(object)
    qt_frame_ready = Signal(object)
    error_ready = Signal(object)
    worker_finished = Signal(object)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        forward_window: Time = _DEFAULT_FORWARD_WINDOW,
        decode_source_resolver: RuntimeDecodeSourceResolver | None = None,
    ) -> None:
        super().__init__(parent)
        if not isinstance(forward_window, Time) or forward_window <= Time.zero():
            raise ValueError("forward_window must be a positive Time")
        if decode_source_resolver is not None and not isinstance(
            decode_source_resolver, RuntimeDecodeSourceResolver
        ):
            raise TypeError(
                "decode_source_resolver must be a RuntimeDecodeSourceResolver"
            )
        self._latest_request: PreviewRequest | None = None
        self._latest_serial = 0
        self._latest_epoch = 0
        self._has_live_request = False
        self._closed = False
        self._signals = _VideoDecodeSignals()
        self._thread = _PreviewVideoDecodeThread(
            self._signals,
            forward_window,
            decode_source_resolver=decode_source_resolver,
        )
        self._signals.frame_ready.connect(self._forward_frame)
        self._signals.error_ready.connect(self._forward_error)
        self._signals.finished.connect(self._task_finished)
        self._thread.start()

    @property
    def retained_tasks(self) -> int:
        return 1 if self._has_live_request else 0

    @property
    def retained_prefetch_frames(self) -> int:
        """Completed lookahead frames retained by the Rust executor (bounded)."""

        return self._thread.retained_prefetch_frames

    @property
    def sessions_opened(self) -> int:
        """Diagnostic count of physical source sessions opened by the executor."""

        return self._thread.sessions_opened

    @property
    def promoted_frames(self) -> int:
        """Diagnostic count of authoritative frames promoted from a prewarm."""

        return self._thread.promoted_frames

    @property
    def promoted_prewarms(self) -> int:
        """Diagnostic count of cut-prewarm promotions."""

        return self._thread.promoted_prewarms

    @property
    def yielded_speculatives(self) -> int:
        """Diagnostic count of speculative decodes yielded to an authoritative frame."""

        return self._thread.yielded_speculatives

    def request(
        self,
        request: PreviewRequest,
    ) -> None:
        if not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest")
        if self._closed:
            raise RuntimeError("PyAV video decoder adapter is closed")
        epoch = self._thread.decode_source_epoch
        duplicate = (
            request == self._latest_request
            and self._has_live_request
            and epoch == self._latest_epoch
        )
        if duplicate:
            # Only a value-identical demand that also passes sample validation
            # is the same authoritative work. An explicit invalid or
            # conflicting sample must still be rejected by the worker with a
            # fresh serial instead of being swallowed as a repeat request.
            if _frame_layers_failure(request) is None:
                return
        self._latest_serial += 1
        self._latest_request = request
        self._latest_epoch = epoch
        self._has_live_request = True
        self._thread.submit(
            request,
            self._latest_serial,
        )

    def set_decode_source_facts(
        self,
        facts: Mapping[tuple[str, int], DecodeStreamFacts] | None,
    ) -> None:
        """Update the runtime media facts used to verify proxies."""

        self._thread.set_decode_source_facts(facts)

    @property
    def decode_source_epoch(self) -> int:
        return self._thread.decode_source_epoch

    @property
    def gop_cache_stats(self) -> dict[str, int]:
        return self._thread.gop_cache_stats

    def request_prepared(self, request: PreviewRequest) -> None:
        if not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest")
        if self._closed:
            raise RuntimeError("PyAV video decoder adapter is closed")
        self._latest_serial += 1
        self._latest_request = request
        self._latest_epoch = self._thread.decode_source_epoch
        self._has_live_request = True
        self._thread.submit_prepared(request, self._latest_serial)

    def request_refreshed(self, request: PreviewRequest) -> None:
        """Re-submit one authoritative demand under the current decode source.

        Called when the same Program demand must be resolved again because its
        physical decode source changed (a verified proxy became usable, or the
        consumer switched its proxy policy). It is deliberately outside the
        value-based duplicate rule: the demand value is identical by definition,
        and a prepared native value of it may still name the previous file. The
        new serial supersedes the in-flight task, so a frame of the old source
        can never overwrite the new one.
        """

        if not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest")
        if self._closed:
            raise RuntimeError("PyAV video decoder adapter is closed")
        self._latest_serial += 1
        self._latest_request = request
        self._latest_epoch = self._thread.decode_source_epoch
        self._has_live_request = True
        self._thread.submit_refreshed(request, self._latest_serial)

    def prefetch(
        self,
        requests: tuple[PreviewRequest, ...],
    ) -> None:
        """Best-effort decode of the bounded same-source future window.

        Unlike :meth:`request`, a lookahead window does not establish or extend
        the authoritative request lifecycle: it is queued for the most recent
        serial and dropped as soon as a newer authoritative request arrives. An
        empty tuple clears the window.
        """

        requests = tuple(requests)
        if any(not isinstance(request, PreviewRequest) for request in requests):
            raise TypeError("requests must be PreviewRequest values")
        if self._closed:
            return
        self._thread.prefetch(
            requests,
            self._latest_serial,
        )

    def prewarm(
        self,
        request: PreviewRequest | None,
    ) -> None:
        """Set or clear the bounded cross-source cut prewarm target.

        A prewarm is a bounded, best-effort future decode for the next Program
        contribution's cut point.  It never becomes the displayed frame without
        a matching authoritative request, and it is dropped on a new
        generation, close or explicit clear.
        """

        if request is not None and not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest or None")
        if self._closed:
            return
        self._thread.prewarm(request)

    def cancel(self, *, generation: int) -> None:
        if self._closed:
            return
        self._thread.cancel(generation)
        if (
            self._latest_request is not None
            and self._latest_request.generation == generation
        ):
            self._latest_request = None
            self._has_live_request = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._latest_request = None
        self._has_live_request = False
        for signal, slot in (
            (self._signals.frame_ready, self._forward_frame),
            (self._signals.error_ready, self._forward_error),
            (self._signals.finished, self._task_finished),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self._thread.request_close()
        if not self._thread.wait(_CLOSE_TIMEOUT_MS):
            _retain_detached_thread(self._thread)

    @Slot(object)
    def _forward_frame(self, delivery: _VideoFrameDelivery) -> None:
        if self._accepts(delivery.serial):
            self.qt_frame_ready.emit(delivery.frame)
            self.frame_ready.emit(delivery.frame.frame)

    @Slot(object)
    def _forward_error(self, failure: _PlaybackVideoFailure) -> None:
        if self._accepts(failure.serial):
            self.error_ready.emit(failure.error)

    @Slot(object)
    def _task_finished(self, completion: _FinishedVideoRequest) -> None:
        if self._closed:
            return
        if completion.serial != self._latest_serial:
            return
        self._has_live_request = False
        if not completion.cancelled:
            self.worker_finished.emit(
                PlaybackWorkerFinished(
                    generation=completion.request.generation,
                    device_epoch=0,
                    kind=PlaybackWorkerKind.VIDEO,
                )
            )

    def _accepts(self, serial: int) -> bool:
        """A frame/error is accepted only for the current live request serial.

        Comparing the serial (not the request value) rejects a delayed
        A -> B -> A delivery whose value again equals the latest request.
        """

        return (
            not self._closed
            and self._has_live_request
            and serial == self._latest_serial
        )


def _frame_layers_failure(request: PreviewRequest) -> _MediaDecodeError | None:
    """Return the typed setup failure for one authoritative frame demand.

    A non-video binding, a missing/invalid layer window sample, a sample that
    conflicts with its layer, or a missing admitted source pixel aspect is
    always rejected before any de-duplication decision, so an explicit invalid
    demand can never be swallowed as a repeat request.  A partial layer set is
    rejected here too: an authoritative frame request never decodes only some
    of its layers.
    """

    for layer in request.layers:
        if layer.binding is not None and layer.binding.kind is not StreamKind.VIDEO:
            return _MediaDecodeError(
                "media_binding_kind_mismatch",
                "Preview binding kind is not video",
            )
        sample = layer.window_sample
        if not isinstance(sample, ProgramExecutionWindowVideoSample):
            return _MediaDecodeError(
                "media_window_sample_missing",
                "Video decode demand requires an exact ProgramExecutionWindowVideoSample",
            )
        if sample.video.clip_id != layer.clip_id:
            return _MediaDecodeError(
                "request_window_sample_mismatch",
                f"Preview layer conflicts with window sample: clip_id "
                f"mismatch: layer={layer.clip_id!r}, sample={sample.video.clip_id!r}",
            )
        mismatch = _check_layer_sample_consistency(layer, sample)
        if mismatch is not None:
            return _MediaDecodeError(
                "request_window_sample_mismatch",
                f"Preview layer conflicts with window sample: {mismatch}",
            )
        if layer.source_pixel_aspect_ratio is None:
            return _MediaDecodeError(
                "video_pixel_aspect_ratio_missing",
                "Video decode demand requires an admitted source pixel aspect ratio",
            )
    return None


def _check_layer_sample_consistency(
    layer: PreviewLayerRequest,
    sample: ProgramExecutionWindowVideoSample,
) -> str | None:
    video = sample.video
    if layer.clip_id != video.clip_id:
        return f"clip_id mismatch: layer={layer.clip_id!r}, sample={video.clip_id!r}"
    if layer.asset_id != video.source.asset_id:
        return f"asset_id mismatch: layer={layer.asset_id!r}, sample={video.source.asset_id!r}"
    if layer.stream_id != video.source.stream_id:
        return f"stream_id mismatch: layer={layer.stream_id!r}, sample={video.source.stream_id!r}"
    if layer.binding != video.binding:
        return f"binding mismatch: layer={layer.binding!r}, sample={video.binding!r}"
    if layer.source_revision != video.media_revision:
        return f"source_revision mismatch: layer={layer.source_revision!r}, sample={video.media_revision!r}"
    if layer.media_target != video.media_target:
        return f"media_target mismatch: layer={layer.media_target!r}, sample={video.media_target!r}"
    if layer.source_time != sample.source_time:
        return f"source_time mismatch: layer={layer.source_time!r}, sample={sample.source_time!r}"
    if layer.sample_time != sample.sample_time:
        return f"sample_time mismatch: layer={layer.sample_time!r}, sample={sample.sample_time!r}"
    if layer.source_frame != sample.source_frame:
        return f"source_frame mismatch: layer={layer.source_frame!r}, sample={sample.source_frame!r}"
    if layer.display_transform != video.display_transform:
        return f"display_transform mismatch: layer={layer.display_transform!r}, sample={video.display_transform!r}"
    if layer.transform != video.transform:
        return f"transform mismatch: layer={layer.transform!r}, sample={video.transform!r}"
    if layer.opacity != video.opacity:
        return f"opacity mismatch: layer={layer.opacity!r}, sample={video.opacity!r}"
    if layer.blend_mode != video.blend_mode:
        return (
            "blend_mode mismatch: "
            f"layer={layer.blend_mode!r}, sample={video.blend_mode!r}"
        )
    if layer.transition_group != video.transition_group:
        return (
            "transition_group mismatch: "
            f"layer={layer.transition_group!r}, sample={video.transition_group!r}"
        )
    if layer.mix_weight != video.mix_weight:
        return (
            "mix_weight mismatch: "
            f"layer={layer.mix_weight!r}, sample={video.mix_weight!r}"
        )
    if layer.fade_color != video.fade_color:
        return (
            "fade_color mismatch: "
            f"layer={layer.fade_color!r}, sample={video.fade_color!r}"
        )
    expected_effects = tuple(
        effect for effect in video.effects if effect in layer.effects
    )
    if layer.effects != expected_effects:
        return (
            "effects mismatch: "
            f"layer={layer.effects!r}, sample={video.effects!r}"
        )
    return None


def encode_native_video_layer(
    module: object,
    layer: PreviewLayerRequest,
    *,
    canvas: ProgramCanvas,
    decode_source: RuntimeDecodeBinding | None = None,
    logical_raster: tuple[int, int] | None = None,
) -> object:
    """Encode one ordered frame layer as a pure native contribution value.

    The Core-issued canvas intent is carried with the contribution so the
    native executor can produce the final canvas-composed Program frame; the
    source pixel aspect travels on the layer demand because it is an admitted
    resource fact, not part of the Program contribution.

    ``decode_source`` is the runtime-resolved file this layer is decoded from:
    the original media or a verified proxy of it.  Only the physical decode
    source, its stream binding and the decode-source kind change; every Program
    value (sample, transform, effects, colour, blend, transition) is untouched.

    ``logical_raster`` is the admitted source display raster of the Program
    source (the original media's coded raster) and is passed only when the
    physical decode raster is smaller, i.e. a verified proxy.  The executor then
    keeps the Program geometry of that raster and samples the proxy raster into
    it, so ``ClipTransform.scale`` never means "proxy pixels".
    """

    if not isinstance(layer, PreviewLayerRequest):
        raise TypeError("layer must be a PreviewLayerRequest")
    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    if decode_source is not None and not isinstance(
        decode_source, RuntimeDecodeBinding
    ):
        raise TypeError("decode_source must be a RuntimeDecodeBinding or None")
    if logical_raster is not None:
        if (
            not isinstance(logical_raster, tuple)
            or len(logical_raster) != 2
            or any(
                isinstance(value, bool)
                or not isinstance(value, int)
                or value <= 0
                for value in logical_raster
            )
        ):
            raise ValueError(
                "logical_raster must be a pair of positive integers or None"
            )
    if decode_source is None:
        media_path = local_media_path_from_target(layer.media_target)
        binding = layer.binding
        if binding is None:
            binding_kind = ""
            container_stream_index = -1
            format_stream_id = None
        else:
            if binding.kind is not StreamKind.VIDEO:
                raise _MediaDecodeError(
                    "media_binding_kind_mismatch",
                    "Preview binding kind is not video",
                )
            binding_kind = binding.kind.value
            container_stream_index = binding.container_stream_index
            format_stream_id = binding.format_stream_id
        decode_source_kind = "original"
    else:
        # A resolved binding already proved the stream binding it decodes.
        media_path = decode_source.path
        binding_kind = decode_source.stream_kind
        container_stream_index = decode_source.container_stream_index
        format_stream_id = decode_source.format_stream_id
        decode_source_kind = decode_source.source_kind.value

    display_transform = layer.display_transform
    transform = layer.transform
    canvas_par = canvas.pixel_aspect_ratio

    return module.NativeExecutionWindowVideo(
        clip_id=layer.clip_id,
        asset_id=layer.asset_id,
        stream_id=layer.stream_id,
        media_path=str(media_path),
        container_stream_index=container_stream_index,
        binding_kind=binding_kind,
        media_revision=layer.source_revision,
        decode_source_kind=decode_source_kind,
        format_stream_id=format_stream_id,
        canvas_width_pixels=canvas.width_pixels,
        canvas_height_pixels=canvas.height_pixels,
        canvas_pixel_aspect_num=canvas_par.numerator,
        canvas_pixel_aspect_den=canvas_par.denominator,
        mirrored_horizontally=display_transform.mirrored_horizontally,
        rotation_degrees_cw=display_transform.rotation_degrees_cw,
        position_x_num=transform.position_x.numerator,
        position_x_den=transform.position_x.denominator,
        position_y_num=transform.position_y.numerator,
        position_y_den=transform.position_y.denominator,
        scale_num=transform.scale.numerator,
        scale_den=transform.scale.denominator,
        clip_rotation_num=transform.rotation_degrees_cw.numerator,
        clip_rotation_den=transform.rotation_degrees_cw.denominator,
        opacity_num=layer.opacity.numerator,
        opacity_den=layer.opacity.denominator,
        transition_group=(
            -1 if layer.transition_group is None else layer.transition_group
        ),
        mix_weight_num=layer.mix_weight.numerator,
        mix_weight_den=layer.mix_weight.denominator,
        fade_red=None if layer.fade_color is None else layer.fade_color.red,
        fade_green=None if layer.fade_color is None else layer.fade_color.green,
        fade_blue=None if layer.fade_color is None else layer.fade_color.blue,
        blend_mode=layer.blend_mode.value,
        clip_mirrored_horizontally=transform.mirror_horizontal,
        source_logical_width_pixels=(
            None if logical_raster is None else logical_raster[0]
        ),
        source_logical_height_pixels=(
            None if logical_raster is None else logical_raster[1]
        ),
        effects=[
            encode_native_effect(module, effect) for effect in layer.effects
        ],
        color_grade=encode_native_color_grade(module, layer.color),
        creative_lut=(
            None
            if layer.lut is None
            else encode_native_lut(
                module,
                size=layer.lut.size,
                intensity=layer.lut.intensity,
                data=layer.lut.data,
            )
        ),
    )


def encode_native_video_demand(
    module: object,
    request: PreviewRequest,
    *,
    decode_source_resolver: RuntimeDecodeSourceResolver | None = None,
    decode_source_facts: Mapping[
        tuple[str, int], DecodeStreamFacts
    ] | None = None,
    on_decode_sources: (
        Callable[[tuple[PreviewDecodeSource, ...]], None] | None
    ) = None,
) -> object:
    """Encode one authoritative multi-layer frame demand as a native value.

    ``decode_source_resolver`` is the single runtime owner that decides whether
    each layer is decoded from the original media or from a verified proxy of
    it.  It only chooses the physical decode source; the Program demand stays
    authoritative and unchanged.  Without a resolver (and without facts) every
    layer decodes from its original media, which is the pre-proxy behaviour.
    """

    if not isinstance(request, PreviewRequest):
        raise TypeError("request must be a PreviewRequest")
    native_layers = []
    decode_sources: list[PreviewDecodeSource] = []
    for layer in request.layers:
        if layer.source_pixel_aspect_ratio is None:
            raise _MediaDecodeError(
                "video_pixel_aspect_ratio_missing",
                "Video decode demand requires an admitted source pixel aspect ratio",
            )
        resolved = _resolve_decode_source(
            layer,
            resolver=decode_source_resolver,
            facts=decode_source_facts,
        )
        decode_sources.append(
            PreviewDecodeSource(
                asset_id=layer.asset_id,
                kind=(
                    DecodeSourceKind.ORIGINAL
                    if resolved is None
                    else resolved.source_kind
                ),
                media_revision=_layer_media_revision(layer, decode_source_facts),
                decision=(
                    DecodeSourceDecision.ORIGINAL
                    if resolved is None
                    else resolved.decision
                ),
                fallback_reason=(
                    None if resolved is None else resolved.fallback_reason
                ),
                decode_source_identity=(
                    "" if resolved is None else resolved.decode_source_identity
                ),
            )
        )
        native_video = encode_native_video_layer(
            module,
            layer,
            canvas=request.canvas,
            decode_source=resolved,
            logical_raster=_logical_source_raster(
                layer,
                resolved,
                decode_source_facts,
            ),
        )
        aspect = layer.source_pixel_aspect_ratio
        source = layer.source_time.to_fraction()
        exact_sample = layer.sample_time.to_fraction()
        native_layers.append(
            module.NativeVideoLayerDemand(
                native_video,
                source_num=source.numerator,
                source_den=source.denominator,
                sample_num=exact_sample.numerator,
                sample_den=exact_sample.denominator,
                source_pixel_aspect_num=aspect.numerator,
                source_pixel_aspect_den=aspect.denominator,
                source_frame=layer.source_frame,
            )
        )
    if on_decode_sources is not None:
        on_decode_sources(tuple(decode_sources))
    program = request.timeline_time.to_fraction()
    scale = request.raster_scale
    return module.NativeVideoDemand(
        native_layers,
        generation=request.generation,
        timeline_id=request.timeline_id,
        program_num=program.numerator,
        program_den=program.denominator,
        preview_scale_num=scale.numerator,
        preview_scale_den=scale.denominator,
        approximate=request.approximate_scrub,
    )


def _layer_media_revision(
    layer: PreviewLayerRequest,
    facts: Mapping[tuple[str, int], DecodeStreamFacts] | None,
) -> str:
    """The observed media revision identity of one layer, or its revision."""

    binding = layer.binding
    if facts is not None and binding is not None:
        stream_facts = facts.get(
            (layer.asset_id, binding.container_stream_index)
        )
        if stream_facts is not None:
            return stream_facts.media_revision
    return str(layer.source_revision)


def _logical_source_raster(
    layer: PreviewLayerRequest,
    resolved: RuntimeDecodeBinding | None,
    facts: Mapping[tuple[str, int], DecodeStreamFacts] | None,
) -> tuple[int, int] | None:
    """The admitted source display raster of a smaller physical decode source.

    The Program's geometry, effects and source-display-pixel quantities are
    defined on the admitted raster of the original media.  A verified proxy may
    decode at a smaller raster (the proxy raster rule only fits the displayed
    size and floors each axis to the encoder alignment), so the executor needs
    that admitted raster to keep the same displayed rectangle.  ``None`` means
    the decoded raster *is* the admitted raster, which is every original-media
    demand and every proxy that happens to keep the full raster.
    """

    if resolved is None or not resolved.is_proxy:
        return None
    binding = layer.binding
    if facts is None or binding is None:
        return None
    stream_facts = facts.get((layer.asset_id, binding.container_stream_index))
    if stream_facts is None:
        return None
    admitted = (stream_facts.coded_width, stream_facts.coded_height)
    if resolved.coded_raster == admitted:
        return None
    return admitted


def _resolve_decode_source(
    layer: PreviewLayerRequest,
    *,
    resolver: RuntimeDecodeSourceResolver | None,
    facts: Mapping[tuple[str, int], DecodeStreamFacts] | None,
) -> RuntimeDecodeBinding | None:
    """The runtime decode source of one layer, or ``None`` (original).

    Resolution is best effort by design: a proxy owner without a cache
    directory, a stale/invalid/unsupported proxy, a changed original revision or
    missing media facts all keep the original media in use. It never blocks
    Preview and never modifies the Project.
    """

    if resolver is None or facts is None:
        return None
    binding = layer.binding
    if binding is None:
        return None
    stream_facts = facts.get((layer.asset_id, binding.container_stream_index))
    if stream_facts is None:
        return None
    source_time = layer.source_time.to_fraction()
    try:
        request = stream_facts.request(
            original_path=local_media_path_from_target(layer.media_target),
            required_start=source_time,
            required_duration=None,
        )
        return resolver.bind(request)
    except Exception:
        # A resolver failure is never a Preview failure: the original path is
        # still a correct decode source for this demand.
        return None


def _frame_identity(
    request: PreviewRequest,
    delivery: object,
    decode_sources: tuple[PreviewDecodeSource, ...],
) -> PreviewFrameIdentity:
    """Name one delivered frame by its own facts, for the ownership ledger.

    The identity never contains a Python ``id`` or a memory address: the
    delivery serial comes from the executor, the raster from the delivered
    payload and the decode-source kind from the resolved physical sources of
    this delivery. The ledger uses it to join a copy measured on the decode
    worker with the acceptance event measured on the GUI thread.
    """

    kinds = "+".join(
        sorted({str(source.kind.value) for source in decode_sources})
    )
    return PreviewFrameIdentity(
        generation=request.generation,
        clip_id=request.clip_id,
        presentation_seconds=request.timeline_time.to_fraction(),
        raster_scale=request.raster_scale,
        raster_width=int(delivery.width),
        raster_height=int(delivery.height),
        serial=int(getattr(delivery, "serial", 0) or 0),
        decode_source_kind=kinds,
    )


def _build_qt_frame(
    request: PreviewRequest,
    delivery: object,
    *,
    decode_sources: tuple[PreviewDecodeSource, ...] = (),
) -> QtAVPreviewFrame:
    # The Rust executor already applied the Core video display transform and
    # owns the final composite Program frame; this bridge only performs the Qt
    # image format conversion and pairing it with the accepted frame identity.
    # Title/Graphics objects paint over the composited raster in Track order and
    # the main Caption Track paints last, exactly like Export.
    try:
        graphics_layer = _prepare_graphics_paint(request)
    except Exception:
        graphics_layer = None
    graphics_record = None if graphics_layer is None else graphics_layer[1]
    graphics_paint = None if graphics_layer is None else graphics_layer[0]
    graphics_payload: bytes | None = None
    ledger = preview_frame_ledger()
    identity = _frame_identity(request, delivery, decode_sources)
    if graphics_paint is not None:
        canvas = request.canvas
        # Overlays are painted exactly once, at the raster this tier delivers.
        width, height = delivery.width, delivery.height
        try:
            started = ledger.start()
            base = _tight_rgb24(
                delivery.payload,
                width,
                height,
                delivery.line_size,
            )
            graphics_payload = _paint_graphics_on_raster(
                base,
                canvas,
                graphics_paint,
                (width, height),
            )
            ledger.record_copy(
                stage=PreviewFrameStage.OVERLAY_RASTER,
                identity=identity,
                byte_count=len(graphics_payload),
                nanos=ledger.elapsed(started),
            )
        except Exception:
            graphics_record = QtPreviewGraphicsPaint(
                object_ids=graphics_record.object_ids,
                requested_families=graphics_record.requested_families,
                painted_families=(),
                missing_glyphs=graphics_record.missing_glyphs,
                restricted=True,
                painted=False,
                reason=GRAPHICS_REASON_PAINT_FAILED,
            )
    caption = _paint_request_caption(
        request,
        delivery,
        payload=graphics_payload,
    )
    painted = None if caption is None else caption[0]
    if painted is not None:
        ledger.record_copy(
            stage=PreviewFrameStage.OVERLAY_RASTER,
            identity=identity,
            byte_count=len(painted),
        )
    # The accepted frame raster is the composited Program raster after every
    # shared overlay stage: Title/Graphics first (in Track order) and then the
    # main Caption Track. When no caption is visible the graphics raster *is*
    # the accepted raster, so it must not be replaced by the raw decoded bytes.
    overlay = painted if painted is not None else graphics_payload
    if overlay is None:
        # The native delivery hands over a mutable transfer buffer; the image
        # wraps it directly and the accepted frame below keeps it alive.
        started = ledger.start()
        raster = delivery.payload_array
        buffer_token = ledger.record_copy(
            stage=PreviewFrameStage.NATIVE_DELIVERY,
            identity=identity,
            byte_count=len(raster),
            nanos=ledger.elapsed(started),
        )
        image = QImage(
            raster,
            delivery.width,
            delivery.height,
            delivery.line_size,
            QImage.Format.Format_RGB888,
        )
    else:
        # The shared caption stage returned the same Program raster with the
        # cue composited on top; Qt only displays what the native stage
        # produced and never owns caption pixels.
        raster = overlay
        buffer_token = ledger.record_copy(
            stage=PreviewFrameStage.NATIVE_DELIVERY,
            identity=identity,
            byte_count=len(overlay),
        )
        image = QImage(
            overlay,
            delivery.width,
            delivery.height,
            delivery.width * 3,
            QImage.Format.Format_RGB888,
        )
    # The image reads the delivered pixels in place; recording the wrap with
    # zero bytes is what makes that a measured fact instead of an assumption.
    ledger.record_copy(
        stage=PreviewFrameStage.QIMAGE_WRAP,
        identity=identity,
        byte_count=0,
        buffer_token=buffer_token,
        storage_key=int(image.cacheKey()),
    )
    if image.isNull():
        raise _MediaDecodeError(
            "media_image_conversion_failed",
            "Decoded video frame could not be converted to QImage",
        )
    presentation = Time.seconds(
        Fraction(delivery.presentation_num, delivery.presentation_den)
    )
    top = request.top_layer
    media_path = local_media_path_from_target(top.media_target)
    return QtAVPreviewFrame(
        request=request,
        frame=AVPreviewFrame(
            generation=request.generation,
            clip_id=request.clip_id,
            presentation_time=request.timeline_time,
            label=_preview_frame_label(
                request.clip_id,
                top.source_frame,
                presentation,
            ),
            raster_scale=request.raster_scale,
            decode_sources=tuple(decode_sources),
            exact=bool(getattr(delivery, "exact", True)),
        ),
        image=image,
        source_presentation_time=presentation,
        source_frame=top.source_frame,
        media_path=media_path,
        caption=None if caption is None else caption[1],
        graphics=graphics_record,
        raster=raster,
    )


def _prepare_graphics_paint(
    request: PreviewRequest,
) -> tuple[object | None, QtPreviewGraphicsPaint] | None:
    """Decide which Title/Graphics objects one monitor frame may paint.

    The requested font identities always stay in the Project; the substitution
    policy is owned by ``movix.media`` and a restricted result is always
    reported back. A frame without graphics objects costs nothing.
    """

    objects = request.graphics
    if not objects:
        return None
    from movix.media.graphics_rendering import (
        GraphicsObjectPaint,
        GraphicsPaint,
        resolve_graphics_fonts_for_preview,
    )

    from movix.media.animation import AnimationRaster
    from movix.media.graphics_rendering import AnimationStickerRaster

    def _sticker(item: object) -> AnimationStickerRaster | None:
        raster = getattr(item, "sticker", None)
        if raster is None:
            return None
        return AnimationStickerRaster(
            raster=AnimationRaster(
                width=raster.width,
                height=raster.height,
                rgba=raster.rgba,
            ),
            source_width=raster.source_width,
            source_height=raster.source_height,
        )

    failure = next(
        (
            item.sticker_failure
            for item in objects
            if getattr(item, "sticker_failure", "")
        ),
        "",
    )
    paint = GraphicsPaint(
        objects=tuple(
            GraphicsObjectPaint(
                graphic=item.graphic,
                opacity=item.opacity,
                reveal_elapsed=item.reveal_elapsed,
                sticker=_sticker(item),
            )
            for item in objects
            if item.fallback_allowed
            and not getattr(item, "sticker_failure", "")
        ),
        allow_fallback=True,
    )
    if not paint.objects:
        return (
            None,
            QtPreviewGraphicsPaint(
                object_ids=tuple(item.object_id for item in objects),
                requested_families=(),
                painted_families=(),
                missing_glyphs=(),
                restricted=True,
                painted=False,
                reason=failure or GRAPHICS_REASON_PAINT_FAILED,
            ),
        )
    try:
        preview = resolve_graphics_fonts_for_preview(paint)
    except MediaError:
        return (
            None,
            QtPreviewGraphicsPaint(
                object_ids=tuple(item.object_id for item in objects),
                requested_families=tuple(
                    item.graphic.text_blocks[0][1].style.font.family
                    for item in objects
                    if item.graphic.text_blocks
                ),
                painted_families=(),
                missing_glyphs=(),
                restricted=True,
                painted=False,
                reason=GRAPHICS_REASON_PAINT_FAILED,
            ),
        )
    requested = tuple(
        resolution.requested.family for resolution in preview.resolutions
    )
    painted = tuple(
        resolution.effective.family for resolution in preview.resolutions
    )
    missing: list[int] = []
    for resolution in preview.resolutions:
        missing.extend(resolution.missing_glyphs)
    reason = failure
    if not reason and any(
        resolution.substituted for resolution in preview.resolutions
    ):
        reason = GRAPHICS_REASON_FONT_UNAVAILABLE
    elif not reason and missing:
        reason = GRAPHICS_REASON_MISSING_GLYPHS
    record = QtPreviewGraphicsPaint(
        object_ids=tuple(item.object_id for item in objects),
        requested_families=requested,
        painted_families=painted,
        missing_glyphs=tuple(sorted(set(missing))),
        restricted=bool(reason),
        painted=True,
        reason=reason,
    )
    return preview, record


def _paint_graphics_on_raster(
    canvas_rgb24: bytes,
    canvas: ProgramCanvas,
    preview: object,
    raster_size: tuple[int, int] | None = None,
) -> bytes:
    """Paint one restricted graphics frame through the shared stage."""

    from movix.media.graphics_rendering import (
        paint_graphics_preview_on_canvas,
    )

    painted, _report = paint_graphics_preview_on_canvas(
        canvas_rgb24,
        canvas,
        preview,  # type: ignore[arg-type]
        raster_size=raster_size,
    )
    return painted


def _paint_request_caption(
    request: PreviewRequest,
    delivery: object,
    *,
    payload: bytes | None = None,
) -> tuple[bytes | None, QtPreviewCaptionPaint] | None:
    """Burn the visible main-Caption-Track cue into the Program raster.

    Returns ``None`` when the frame carries no caption, so an absent cue costs
    nothing.  Otherwise returns the tightly packed RGB24 payload produced by the
    one shared native caption stage (``None`` when nothing was painted) plus its
    reliability record.

    This stage never raises for a caption problem: the composited Program frame
    stays valid and the record marks the result restricted, so a missing font or
    a refused fallback can never be mistaken for a reliable caption burn-in.
    """

    caption = request.caption
    if caption is None:
        return None
    canvas = request.canvas
    # The cue is composited on the exact raster this tier delivers, so the
    # preview raster tier never needs a second caption layout pass.
    width, height = delivery.width, delivery.height
    canvas_rgb24: bytes | None = None
    if payload is not None:
        canvas_rgb24 = payload
    else:
        try:
            canvas_rgb24 = _tight_rgb24(
                delivery.payload,
                width,
                height,
                delivery.line_size,
            )
        except _MediaDecodeError:
            canvas_rgb24 = None
    if canvas_rgb24 is None:
        return (
            None,
            _restricted_caption(caption, CAPTION_REASON_CANVAS_MISMATCH),
        )
    return _compose_caption(
        canvas_rgb24,
        canvas,
        caption,
        (width, height),
    )


def _prepare_caption_paint(
    caption: PreviewCaptionRequest,
) -> tuple[CaptionPaint | None, QtPreviewCaptionPaint]:
    """Decide what one caption frame may paint, without painting it.

    The requested font identity always stays in the Project; the substitution
    policy is owned by ``movix.media`` and a restricted result is always
    reported back.  A refused fallback paints nothing and returns a paint of
    ``None`` together with its restriction record.
    """

    requested = caption.style.font
    try:
        resolution = resolve_caption_font_for_preview(requested, caption.text)
    except MediaError:
        return None, _restricted_caption(
            caption, CAPTION_REASON_PAINT_FAILED
        )
    reason = ""
    paint_style = caption.style
    if resolution.substituted:
        # The substitution policy is owned by movix.media; this adapter only
        # reports which family the shared stage will really use.
        reason = CAPTION_REASON_FONT_UNAVAILABLE
        paint_style = replace(caption.style, font=resolution.effective)
    elif resolution.missing_glyphs:
        reason = CAPTION_REASON_MISSING_GLYPHS
    if reason and not caption.fallback_allowed:
        return None, _restricted_caption(
            caption, CAPTION_REASON_FALLBACK_REFUSED
        )
    paint = CaptionPaint(
        text=caption.text,
        style=paint_style,
        allow_fallback=bool(reason),
    )
    predicted = QtPreviewCaptionPaint(
        track_id=caption.track_id,
        cue_id=caption.cue_id,
        requested_family=requested.family,
        painted_family=paint_style.font.family,
        missing_glyphs=resolution.missing_glyphs,
        restricted=bool(reason),
        painted=True,
        reason=reason,
    )
    return paint, predicted


def _compose_caption(
    canvas_rgb24: bytes,
    canvas: ProgramCanvas,
    caption: PreviewCaptionRequest,
    raster_size: tuple[int, int] | None = None,
) -> tuple[bytes | None, QtPreviewCaptionPaint]:
    """Paint one cue through the shared stage and report its reliability.

    The requested font identity always stays in the Project; a substitute family
    and a system fallback face exist only for this monitor frame and are always
    reported back.
    """

    paint, predicted = _prepare_caption_paint(caption)
    if paint is None:
        return None, predicted
    try:
        painted, report = paint_caption_on_canvas(
            canvas_rgb24,
            canvas,
            paint,
            raster_size=raster_size,
        )
    except MediaError:
        return (
            None,
            _restricted_caption(caption, CAPTION_REASON_PAINT_FAILED),
        )
    if not predicted.reason and (report.missing_glyphs or report.used_fallback):
        # The shared stage drew a character from a fallback face although the
        # family observation looked complete: report what was painted, not the
        # earlier prediction.
        predicted = replace(predicted, reason=CAPTION_REASON_MISSING_GLYPHS)
    # The requested font's own gaps are the user-visible fact; the stage report
    # only names the characters that really came from another face.
    return painted, replace(
        predicted,
        painted_family=report.resolved_family or predicted.painted_family,
        missing_glyphs=report.missing_glyphs or predicted.missing_glyphs,
        restricted=bool(predicted.reason),
    )


def _restricted_caption(
    caption: PreviewCaptionRequest,
    reason: str,
) -> QtPreviewCaptionPaint:
    """Describe a caption that produced no pixels for this Program frame."""

    return QtPreviewCaptionPaint(
        track_id=caption.track_id,
        cue_id=caption.cue_id,
        requested_family=caption.style.font.family,
        painted_family="",
        missing_glyphs=(),
        restricted=True,
        painted=False,
        reason=reason,
    )


def _tight_rgb24(
    payload: object,
    width: int,
    height: int,
    line_size: int,
) -> bytes:
    """Return the native payload as tightly packed RGB24 rows."""

    row_bytes = width * 3
    data = bytes(payload)
    if line_size == row_bytes:
        if len(data) != row_bytes * height:
            raise _MediaDecodeError(
                "media_frame_payload_invalid",
                "Decoded video frame payload does not match its dimensions",
            )
        return data
    if line_size < row_bytes or len(data) < line_size * height:
        raise _MediaDecodeError(
            "media_frame_payload_invalid",
            "Decoded video frame payload does not match its dimensions",
        )
    return b"".join(
        data[row * line_size : row * line_size + row_bytes]
        for row in range(height)
    )


def _decode_error(error: BaseException) -> _MediaDecodeError:
    code = getattr(error, "code", None)
    message = getattr(error, "message", None)
    if isinstance(code, str) and code:
        return _MediaDecodeError(code, str(message or error))
    return _MediaDecodeError("media_decode_failed", str(error))


def _next_delivery(executor: object, timeout_ms: float) -> object | None:
    """Read one delivery, waiting at most ``timeout_ms``.

    ``None`` means "nothing ready yet" (or closed); the caller distinguishes
    them with :func:`_executor_closed`.  An executor that only offers the
    blocking read (a test double or an older build) keeps working unchanged.
    """

    reader = getattr(executor, "run_next_timeout", None)
    if reader is None:
        return executor.run_next()
    return reader(timeout_ms)


def _executor_closed(executor: object) -> bool:
    return bool(getattr(executor, "closed", None))


def _same_demand_identity(first: object, second: object) -> bool:
    """Whether two demands are the same complete Program demand.

    A cheap identity pre-filter answers the common mismatch, and the full value
    comparison then decides: the edit frame, generation, contribution stack,
    media revision, raster scale and every other demand field must match before
    one encoded value may answer the other demand.  A bare frame number is
    never enough.
    """

    if first is second:
        return True
    try:
        if (
            first.generation != second.generation
            or first.timeline_id != second.timeline_id
            or first.timeline_time != second.timeline_time
            or first.raster_scale != second.raster_scale
            or len(first.layers) != len(second.layers)
            or tuple(layer.clip_id for layer in first.layers)
            != tuple(layer.clip_id for layer in second.layers)
        ):
            return False
    except AttributeError:  # pragma: no cover - defensive
        return False
    return first == second


def _retain_detached_thread(thread: QThread) -> None:
    """Keep a timed-out worker alive until it returns, without a connect race.

    The set is populated first, the ``finished`` signal is connected second,
    and ``isFinished()`` is re-checked third.  A thread that already returned
    before the connection is still discarded here; a thread that returns after
    the connection is discarded by the signal; a thread that returns between
    the two is caught by the re-check.  No interleaving can retain it forever.
    """

    _DETACHED_VIDEO_THREADS.add(thread)
    thread.finished.connect(lambda: _DETACHED_VIDEO_THREADS.discard(thread))
    if thread.isFinished():
        _DETACHED_VIDEO_THREADS.discard(thread)


def media_dependency_available() -> bool:
    return find_spec("movix._native") is not None


def local_media_path_from_target(target: LocalSemanticMediaTarget) -> Path:
    """Qt-facing alias of the one Media host-path conversion."""

    try:
        return local_media_path(target)
    except MediaError as error:
        raise _MediaDecodeError(error.code, error.message) from error


def _video_frame_to_qimage(frame: DecodedVideoFrame) -> QImage:
    if not isinstance(frame, DecodedVideoFrame):
        raise TypeError("frame must be a DecodedVideoFrame")
    image = QImage(
        frame.payload,
        frame.width,
        frame.height,
        frame.line_size,
        QImage.Format.Format_RGB888,
    ).copy()
    if image.isNull():
        raise _MediaDecodeError(
            "media_image_conversion_failed",
            "Decoded video frame could not be converted to QImage",
        )
    return image


def build_program_canvas_frame(request: PreviewRequest) -> QtAVPreviewFrame:
    """Compose one caption-only Program frame through the shared stages.

    A demand without video layers is the Program canvas frame: the shared
    compositor supplies the canonical black canvas of ``request.canvas`` and the
    shared caption stage paints the cue in the same call, exactly like an Export
    frame over a Program gap.  No video source is faked, no media admission is
    bypassed, no decoder is involved and no second compositor exists.

    The returned frame carries the same request, the same generation and the
    same presentation identity the decoder path would produce, so the ordinary
    acceptance path (generation match, stale rejection, scopes freshness)
    applies unchanged.
    """

    if not isinstance(request, PreviewRequest):
        raise TypeError("request must be a PreviewRequest")
    if request.has_video_layers:
        raise ValueError("a Program canvas frame requires a layer-less demand")
    canvas = request.canvas
    width, height = preview_display_raster_size(canvas, request.raster_scale)
    caption = request.caption
    caption_record: QtPreviewCaptionPaint | None = None
    paint: CaptionPaint | None = None
    try:
        graphics_layer = _prepare_graphics_paint(request)
    except Exception:
        graphics_layer = None
    graphics_record = None if graphics_layer is None else graphics_layer[1]
    graphics_paint = None if graphics_layer is None else graphics_layer[0]
    ledger = preview_frame_ledger()
    identity = PreviewFrameIdentity(
        generation=request.generation,
        clip_id=request.presentation_id,
        presentation_seconds=request.timeline_time.to_fraction(),
        raster_scale=request.raster_scale,
        raster_width=width,
        raster_height=height,
    )

    final_token = 0

    def record(stage: PreviewFrameStage, payload: object) -> int:
        nonlocal final_token
        final_token = ledger.record_copy(
            stage=stage,
            identity=identity,
            byte_count=len(payload),
        )
        return final_token

    if graphics_paint is not None:
        try:
            payload = compose_program_canvas_layers(
                canvas,
                (),
                raster_scale=request.raster_scale,
            )
            record(PreviewFrameStage.NATIVE_DELIVERY, payload)
            payload = _paint_graphics_on_raster(
                payload,
                canvas,
                graphics_paint,
                (width, height),
            )
            record(PreviewFrameStage.OVERLAY_RASTER, payload)
        except MediaError:
            graphics_record = QtPreviewGraphicsPaint(
                object_ids=graphics_record.object_ids,
                requested_families=graphics_record.requested_families,
                painted_families=(),
                missing_glyphs=graphics_record.missing_glyphs,
                restricted=True,
                painted=False,
                reason=GRAPHICS_REASON_PAINT_FAILED,
            )
            payload = compose_program_canvas_layers(
                canvas,
                (),
                raster_scale=request.raster_scale,
            )
            record(PreviewFrameStage.NATIVE_DELIVERY, payload)
    else:
        payload = compose_program_canvas_layers(
            canvas,
            (),
            raster_scale=request.raster_scale,
        )
        record(PreviewFrameStage.NATIVE_DELIVERY, payload)
    if caption is not None:
        paint, caption_record = _prepare_caption_paint(caption)
        if paint is not None:
            from movix.media.caption_rendering import (
                paint_caption_on_canvas,
            )

            payload, _report = paint_caption_on_canvas(
                payload,
                canvas,
                paint,
                raster_size=(width, height),
            )
            record(PreviewFrameStage.OVERLAY_RASTER, payload)
    # The canvas frame arrives as a native-produced raster; the shared
    # graphics/caption stages each returned a new one on top of it, and the
    # QImage below reads the last of them in place.
    image = QImage(
        payload,
        width,
        height,
        width * 3,
        QImage.Format.Format_RGB888,
    )
    ledger.record_copy(
        stage=PreviewFrameStage.QIMAGE_WRAP,
        identity=identity,
        byte_count=0,
        buffer_token=final_token,
        storage_key=int(image.cacheKey()),
    )
    if image.isNull():
        raise _MediaDecodeError(
            "media_image_conversion_failed",
            "The Program canvas frame could not be converted to QImage",
        )
    return QtAVPreviewFrame(
        request=request,
        frame=AVPreviewFrame(
            generation=request.generation,
            clip_id=request.presentation_id,
            presentation_time=request.timeline_time,
            label=_program_canvas_frame_label(request.timeline_time),
            raster_scale=request.raster_scale,
            # A layer-less Program frame decodes nothing, so it has no physical
            # decode source at all: the shared compositor supplies the canvas.
            decode_sources=(),
        ),
        image=image,
        source_presentation_time=request.timeline_time,
        source_frame=None,
        media_path=None,
        caption=caption_record,
        graphics=graphics_record,
        raster=payload,
    )


def _preview_frame_label(
    clip_id: EntityId,
    source_frame: int | None,
    presentation_time: Time,
) -> str:
    frame_text = "unknown" if source_frame is None else str(source_frame)
    return (
        f"REAL FRAME  clip={clip_id}  source_frame={frame_text}  "
        f"pts={_format_fraction(presentation_time.to_fraction())}s"
    )


def _program_canvas_frame_label(timeline_time: Time) -> str:
    """Technical label of a Program canvas frame (no media source)."""

    return (
        "PROGRAM CANVAS  source=none  "
        f"pts={_format_fraction(timeline_time.to_fraction())}s"
    )


def _format_fraction(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


__all__ = [
    "CAPTION_REASON_CANVAS_MISMATCH",
    "CAPTION_REASON_FALLBACK_REFUSED",
    "CAPTION_REASON_FONT_UNAVAILABLE",
    "CAPTION_REASON_MISSING_GLYPHS",
    "CAPTION_REASON_PAINT_FAILED",
    "PyAVVideoDecoderAdapter",
    "QtAVPreviewFrame",
    "QtPreviewCaptionPaint",
    "QtPreviewFrame",
    "build_program_canvas_frame",
    "encode_native_video_demand",
    "encode_native_video_layer",
    "media_dependency_available",
    "local_media_path_from_target",
]
