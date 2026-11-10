"""Bounded, opt-in ownership and copy accounting for the Preview frame path.

Owner: ``movix.app``. This module answers one question with measurements
instead of assumptions: which stages of the Program Preview frame path really
copy, reallocate or extend the lifetime of pixel memory, and how many bytes
they move.

It is a diagnostic, never a product behaviour: the ledger is disabled by
default, a disabled ledger returns immediately from every record call, and
nothing here reads media, changes a Project, history, revision, renderer,
decoder, clock or scheduler. The records are bounded (a fixed ring of recent
records plus one running total per stage) and the state can be drained per
window with :meth:`PreviewFrameLedger.snapshot`.

Identity rules this module relies on:

* a frame is identified by its own facts — generation, contribution, Program
  time, raster tier and delivered raster — never by a Python ``id`` and never
  by a raw memory address;
* a *pixel buffer* carried across the native/Python/Qt boundary gets a
  ledger-minted monotonic token, so two frames that share a buffer and two
  buffers that share a frame are both visible without touching pointers;
* a ``QImage`` or ``QPixmap`` storage is identified by Qt's documented
  ``cacheKey()``, which is stable for exactly as long as that storage lives.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from threading import RLock
import time

_MAX_RECORDS = 512
"""Upper bound on retained recent records, so a long run stays bounded."""

_MAX_FRAME_BYTES = 512
"""Upper bound on the frame -> payload byte size lookup used for retention."""


class PreviewFrameStage(str, Enum):
    """One stage of the frame path that copies or allocates pixel memory."""

    NATIVE_DELIVERY = "native_delivery"
    """The native compositor payload becomes the Python delivery buffer."""

    OVERLAY_RASTER = "overlay_raster"
    """A shared graphics/caption stage returned a new full-frame raster."""

    QIMAGE_WRAP = "qimage_wrap"
    """A ``QImage`` was created over the delivered buffer (no copy)."""

    QPIXMAP_CONVERSION = "qpixmap_conversion"
    """A ``QImage`` became a ``QPixmap`` (format conversion and allocation)."""

    DISPLAY_SCALE = "display_scale"
    """The pixmap was resampled to the monitor canvas physical pixels."""

    CANVAS_PAINT = "canvas_paint"
    """The monitor painted the canvas (the platform backing store decides)."""


class PreviewFrameEvent(str, Enum):
    """What happened to one delivered frame's ownership."""

    ACCEPTED = "accepted"
    DROPPED = "dropped"
    REPLACED = "replaced"
    RELEASED = "released"


@dataclass(frozen=True, slots=True)
class PreviewFrameIdentity:
    """The comparable facts of one delivered Preview frame.

    ``serial`` is the delivery serial when the recording site knows it and
    ``decode_source_kind`` is the physical decode source; both stay optional so
    the app-side owner can record lifecycle events from the frame it already
    holds instead of inventing values.
    """

    generation: int
    clip_id: str
    presentation_seconds: Fraction
    raster_scale: Fraction
    raster_width: int
    raster_height: int
    serial: int = 0
    decode_source_kind: str = ""

    def __post_init__(self) -> None:
        for name in ("generation", "raster_width", "raster_height", "serial"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
        if not isinstance(self.clip_id, str):
            raise TypeError("clip_id must be a string")
        for name in ("presentation_seconds", "raster_scale"):
            if not isinstance(getattr(self, name), Fraction):
                raise TypeError(f"{name} must be a Fraction")
        if self.raster_width <= 0 or self.raster_height <= 0:
            raise ValueError("raster dimensions must be positive")
        if not isinstance(self.decode_source_kind, str):
            raise TypeError("decode_source_kind must be a string")

    @property
    def key(self) -> tuple[int, str, Fraction, Fraction]:
        """The lifetime key shared by the display and acceptance sites."""

        return (
            self.generation,
            self.clip_id,
            self.presentation_seconds,
            self.raster_scale,
        )


@dataclass(frozen=True, slots=True)
class PreviewFrameCopyRecord:
    """One measured copy or allocation stage of one frame."""

    stage: PreviewFrameStage
    identity: PreviewFrameIdentity
    byte_count: int
    nanos: int
    buffer_token: int
    storage_key: int


@dataclass(frozen=True, slots=True)
class PreviewFrameLifecycleRecord:
    """One ownership transition of one frame (or of the whole buffer)."""

    event: PreviewFrameEvent
    identity: PreviewFrameIdentity | None
    reason: str
    retained_frames: int
    retained_bytes: int
    nanos: int


@dataclass(frozen=True, slots=True)
class PreviewFrameStageTotal:
    """Running totals of one stage inside the current snapshot window."""

    stage: PreviewFrameStage
    copies: int
    byte_count: int
    nanos: int


@dataclass(frozen=True, slots=True)
class PreviewFrameLedgerSnapshot:
    """One drained window of frame-ownership evidence."""

    enabled: bool
    window_seconds: float
    stages: tuple[PreviewFrameStageTotal, ...]
    events: tuple[tuple[str, int], ...]
    retained: tuple[tuple[str, int], ...]
    peak_retained_bytes: int
    records: tuple[PreviewFrameCopyRecord | PreviewFrameLifecycleRecord, ...]


def _elapsed_nanos(started: int | None) -> int:
    return 0 if started is None else time.perf_counter_ns() - started


class PreviewFrameLedger:
    """Bounded owner of the frame-ownership evidence of one application run.

    Every method is safe to call from the decode worker and from the GUI
    thread: the recording sites really do run on both, and a copy that happens
    on the worker must be counted exactly once.
    """

    def __init__(
        self,
        *,
        max_records: int = _MAX_RECORDS,
        max_frame_bytes: int = _MAX_FRAME_BYTES,
    ) -> None:
        for name, value in (
            ("max_records", max_records),
            ("max_frame_bytes", max_frame_bytes),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be positive")
        self._lock = RLock()
        self._max_records = max_records
        self._max_frame_bytes = max_frame_bytes
        self._enabled = False
        self._started_at = 0.0
        self._records: list[
            PreviewFrameCopyRecord | PreviewFrameLifecycleRecord
        ] = []
        self._stages: dict[PreviewFrameStage, list[int]] = {}
        self._events: dict[str, int] = {}
        self._retained: dict[str, int] = {}
        self._frame_bytes: dict[
            tuple[int, str, Fraction, Fraction], int
        ] = {}
        self._peak_retained_bytes = 0
        self._next_buffer_token = 1

    @property
    def enabled(self) -> bool:
        return self._enabled

    def enable(self, *, now: float | None = None) -> None:
        """Start a fresh observation window."""

        with self._lock:
            self._enabled = True
            self._started_at = time.perf_counter() if now is None else now
            self._reset_locked()

    def disable(self) -> None:
        """Stop observing and drop every record and total."""

        with self._lock:
            self._enabled = False
            self._reset_locked()

    def reset(self) -> None:
        """Drop the current window's records and totals, keeping the switch."""

        with self._lock:
            self._reset_locked()
            if self._enabled:
                self._started_at = time.perf_counter()

    def _reset_locked(self) -> None:
        self._records.clear()
        self._stages.clear()
        self._events.clear()
        self._retained.clear()
        self._frame_bytes.clear()
        self._peak_retained_bytes = 0

    def start(self) -> int | None:
        """Return a start stamp for a measured stage, or ``None`` when off."""

        return time.perf_counter_ns() if self._enabled else None

    def elapsed(self, started: int | None) -> int:
        """Nanoseconds since ``started``; zero when the stage was not timed."""

        return _elapsed_nanos(started)

    def record_copy(
        self,
        *,
        stage: PreviewFrameStage,
        identity: PreviewFrameIdentity,
        byte_count: int,
        nanos: int = 0,
        buffer_token: int = 0,
        storage_key: int = 0,
    ) -> int:
        """Record one copy stage and return the pixel buffer's token.

        The returned token identifies the delivered pixel buffer for the rest
        of its life (0 when the ledger is off). Recording a stage with
        ``byte_count == 0`` is how a zero-copy boundary — a ``QImage``
        wrapped over an existing buffer — becomes visible instead of being
        assumed.
        """

        if not isinstance(stage, PreviewFrameStage):
            raise TypeError("stage must be a PreviewFrameStage")
        if not isinstance(identity, PreviewFrameIdentity):
            raise TypeError("identity must be a PreviewFrameIdentity")
        for name, value in (
            ("byte_count", byte_count),
            ("nanos", nanos),
            ("storage_key", storage_key),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 0:
                raise ValueError(f"{name} must not be negative")
        with self._lock:
            if not self._enabled:
                return 0
            token = buffer_token or self._next_buffer_token
            if not buffer_token:
                self._next_buffer_token += 1
            record = PreviewFrameCopyRecord(
                stage=stage,
                identity=identity,
                byte_count=byte_count,
                nanos=nanos,
                buffer_token=token,
                storage_key=storage_key,
            )
            self._append_locked(record)
            totals = self._stages.setdefault(stage, [0, 0, 0])
            totals[0] += 1
            totals[1] += byte_count
            totals[2] += nanos
            if stage is PreviewFrameStage.NATIVE_DELIVERY:
                self._remember_frame_bytes_locked(identity, byte_count)
            return token

    def _remember_frame_bytes_locked(
        self,
        identity: PreviewFrameIdentity,
        byte_count: int,
    ) -> None:
        self._frame_bytes[identity.key] = byte_count
        while len(self._frame_bytes) > self._max_frame_bytes:
            oldest = next(iter(self._frame_bytes))
            del self._frame_bytes[oldest]

    def frame_bytes(self, identity: PreviewFrameIdentity | None) -> int:
        """Delivered payload bytes of one frame, or 0 when it is unknown."""

        if identity is None:
            return 0
        with self._lock:
            return self._frame_bytes.get(identity.key, 0)

    def retained_bytes(
        self,
        identities: tuple[PreviewFrameIdentity, ...],
    ) -> int:
        """Sum of the delivered payloads currently held by the given frames."""

        with self._lock:
            return sum(
                self._frame_bytes.get(identity.key, 0)
                for identity in identities
            )

    def record_frame(
        self,
        *,
        event: PreviewFrameEvent,
        identity: PreviewFrameIdentity | None = None,
        reason: str = "",
        retained_frames: int = 0,
        retained_bytes: int = 0,
        nanos: int = 0,
    ) -> None:
        """Record one ownership transition and the retained bytes after it."""

        if not isinstance(event, PreviewFrameEvent):
            raise TypeError("event must be a PreviewFrameEvent")
        if identity is not None and not isinstance(
            identity, PreviewFrameIdentity
        ):
            raise TypeError("identity must be a PreviewFrameIdentity or None")
        if not isinstance(reason, str):
            raise TypeError("reason must be a string")
        for name, value in (
            ("retained_frames", retained_frames),
            ("retained_bytes", retained_bytes),
            ("nanos", nanos),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 0:
                raise ValueError(f"{name} must not be negative")
        with self._lock:
            if not self._enabled:
                return
            self._append_locked(
                PreviewFrameLifecycleRecord(
                    event=event,
                    identity=identity,
                    reason=reason,
                    retained_frames=retained_frames,
                    retained_bytes=retained_bytes,
                    nanos=nanos,
                )
            )
            self._events[event.value] = self._events.get(event.value, 0) + 1
            if retained_bytes > self._peak_retained_bytes:
                self._peak_retained_bytes = retained_bytes

    def record_retention(self, owner: str, byte_count: int) -> None:
        """Publish how many pixel bytes one product owner currently retains.

        Recording 0 is the release evidence: it says this owner no longer holds
        a frame, not that the number happened to be small.
        """

        if not isinstance(owner, str) or not owner:
            raise ValueError("owner must be a non-empty string")
        if isinstance(byte_count, bool) or not isinstance(byte_count, int):
            raise TypeError("byte_count must be an integer")
        if byte_count < 0:
            raise ValueError("byte_count must not be negative")
        with self._lock:
            if not self._enabled:
                return
            self._retained[owner] = byte_count

    def _append_locked(
        self,
        record: PreviewFrameCopyRecord | PreviewFrameLifecycleRecord,
    ) -> None:
        self._records.append(record)
        if len(self._records) > self._max_records:
            self._records = self._records[-self._max_records :]

    def snapshot(
        self,
        *,
        reset: bool = True,
        now: float | None = None,
    ) -> PreviewFrameLedgerSnapshot:
        """Return the current window's evidence, and by default drain it."""

        with self._lock:
            finished = time.perf_counter() if now is None else now
            snapshot = PreviewFrameLedgerSnapshot(
                enabled=self._enabled,
                window_seconds=(
                    max(0.0, finished - self._started_at)
                    if self._enabled and self._started_at
                    else 0.0
                ),
                stages=tuple(
                    PreviewFrameStageTotal(
                        stage=stage,
                        copies=values[0],
                        byte_count=values[1],
                        nanos=values[2],
                    )
                    for stage, values in self._stages.items()
                ),
                events=tuple(sorted(self._events.items())),
                retained=tuple(sorted(self._retained.items())),
                peak_retained_bytes=self._peak_retained_bytes,
                records=tuple(self._records),
            )
            if reset:
                self._reset_locked()
                if self._enabled:
                    self._started_at = finished
            return snapshot


_APPLICATION_LEDGER = PreviewFrameLedger()


def preview_frame_ledger() -> PreviewFrameLedger:
    """Return the one application-global frame-ownership ledger."""

    return _APPLICATION_LEDGER


def enable_preview_frame_ledger(
    ledger: PreviewFrameLedger | None = None,
) -> PreviewFrameLedger:
    """Turn frame-ownership recording on for this application run."""

    target = _APPLICATION_LEDGER if ledger is None else ledger
    if not isinstance(target, PreviewFrameLedger):
        raise TypeError("ledger must be a PreviewFrameLedger")
    target.enable()
    return target


def disable_preview_frame_ledger() -> None:
    """Turn recording off and drop everything it retained."""

    _APPLICATION_LEDGER.disable()
