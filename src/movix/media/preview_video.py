"""Persistent, strictly bound native video decode sessions for Program Preview.

The physical decode owner is the local Rust session in ``movix._native``.  The
Python type keeps the existing public boundary: one open bound video stream
decoded through a bounded cursor, exact source-local presentation time, strict
binding, generation discontinuity, and cooperative cancellation.  It never
resolves Timeline, Clip, Track, or Transition semantics.

The RGB24 frame that crosses this boundary is the current single CPU
presentation path for the first production milestone; it is not registered as
a long-term public engine interface.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from threading import RLock
from types import ModuleType
from typing import Any

from movix.core import ContainerStreamBinding, StreamKind, Time

from ._native import load_native_module
from .errors import _media_error


_DEFAULT_FORWARD_WINDOW = Time(1, 1)
"""Largest forward PTS gap decoded sequentially before an explicit seek."""

PREVIEW_DECODER_IMPLEMENTATION_VERSION = 1
"""Version of the Preview decoded-frame selection/decoding implementation.

Every cached frame is bound to this value, so a change in frame selection,
colour conversion or rasterisation invalidates older pixels instead of mixing
two implementations in one cache.
"""

DEFAULT_PREVIEW_FRAME_CACHE_BYTES = 256 * 1024 * 1024
"""Process-wide byte budget of the shared Preview frame cache."""

DEFAULT_PREVIEW_FRAMES_PER_SOURCE = 64
"""Largest number of cached frames one source may occupy (40-64 policy)."""


class PreviewVideoDecodeCancelled(Exception):
    """Cooperative cancellation marker; never surfaced as a media failure."""


class PreviewVideoCancelToken:
    """Cross-thread atomic cancel flag for one native preview session.

    The owning decode worker flips the flag from the UI thread; the native
    session observes it inside FFmpeg's I/O interrupt callback, so a blocking
    read or seek can be aborted while the worker is detached from the GIL.
    The flag is a runtime value only: it never enters the Project, history, or
    any saved document.
    """

    def __init__(self) -> None:
        module = load_native_module()
        self._native = module.NativeCancelToken()

    def cancel(self) -> None:
        """Request cancellation of the in-flight native work."""

        self._native.cancel()

    def reset(self) -> None:
        """Clear the flag before a new, still-current decode begins."""

        self._native.reset()

    @property
    def cancelled(self) -> bool:
        return bool(self._native.cancelled)


@dataclass(frozen=True, slots=True)
class PreviewVideoSource:
    """Physical identity of one strictly bound video stream."""

    media_path: Path
    binding: ContainerStreamBinding

    def __post_init__(self) -> None:
        try:
            path = Path(self.media_path)
        except TypeError as error:
            raise TypeError("media_path must be path-like") from error
        object.__setattr__(self, "media_path", path)
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("binding must be a ContainerStreamBinding")
        if self.binding.kind is not StreamKind.VIDEO:
            raise _media_error(
                "media_binding_kind_mismatch",
                "Saved binding is not a video binding",
                container_stream_index=self.binding.container_stream_index,
            )


@dataclass(frozen=True, slots=True)
class DecodedVideoFrame:
    """One raw RGB24 frame at an exact source-local presentation time."""

    presentation_time: Time
    width: int
    height: int
    line_size: int
    payload: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.presentation_time, Time):
            raise TypeError("presentation_time must be a Time")
        for field in ("width", "height", "line_size"):
            value = getattr(self, field)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value <= 0
            ):
                raise ValueError(f"{field} must be a positive integer")
        if self.line_size < self.width * 3:
            raise ValueError("line_size must cover one RGB24 scanline")
        if not isinstance(self.payload, bytes):
            raise TypeError("payload must be bytes")
        if len(self.payload) < self.line_size * self.height:
            raise ValueError("payload must cover every RGB24 scanline")


@dataclass(frozen=True, slots=True)
class PreviewFrameCacheKey:
    """Exact identity of one cached Preview frame.

    A cached frame is only ever reused for the same source file, the same media
    revision, the same container stream binding, the exact source presentation
    time it was decoded for, the same preview raster scale and the same decoder
    implementation version. No field may be omitted to "improve" the hit rate:
    two frames that differ in any of them are different pictures.
    """

    source_identity: str
    media_revision: str
    binding: ContainerStreamBinding
    presentation_time: Time
    raster_scale: Fraction
    decoder_version: int = PREVIEW_DECODER_IMPLEMENTATION_VERSION

    def __post_init__(self) -> None:
        for name in ("source_identity", "media_revision"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty string")
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("binding must be a ContainerStreamBinding")
        if self.binding.kind is not StreamKind.VIDEO:
            raise ValueError("cached preview frames belong to a video binding")
        if not isinstance(self.presentation_time, Time):
            raise TypeError("presentation_time must be a Time")
        if not isinstance(self.raster_scale, Fraction) or self.raster_scale <= 0:
            raise ValueError("raster_scale must be a positive Fraction")
        if (
            isinstance(self.decoder_version, bool)
            or not isinstance(self.decoder_version, int)
            or self.decoder_version < 1
        ):
            raise ValueError("decoder_version must be a positive integer")


@dataclass(frozen=True, slots=True)
class PreviewFrameCacheStats:
    """Diagnostic counters of the shared Preview frame cache."""

    frames: int
    sources: int
    bytes_used: int
    byte_budget: int
    hits: int
    misses: int
    evictions: int
    stale_generation_drops: int
    revision_invalidations: int


@dataclass(frozen=True, slots=True)
class _CachedPreviewFrame:
    frame: DecodedVideoFrame
    generation: int
    byte_size: int


class PreviewFrameCache:
    """Bounded, revision-bound in-memory cache of decoded Preview frames.

    This is runtime state and nothing else: it never enters the Project,
    history, dirty, revision, Export or any saved document, and an Export never
    reads from it. Its purpose is to stop a scrub that returns to an already
    decoded region from paying for the same long-GOP seek again.

    Guarantees:

    * every entry is bound to the source identity, media revision, stream
      binding, exact presentation PTS, raster scale and decoder implementation
      version of the request that produced it;
    * a revision change for a source drops every frame of that source, so a
      replaced file can never be served from the previous file's pixels;
    * a frame decoded for an older generation may not overwrite the cache of a
      newer demand for the same source;
    * one source keeps at most ``max_frames_per_source`` frames and the whole
      cache honours one global byte budget with least-recently-used eviction.
    """

    def __init__(
        self,
        *,
        max_bytes: int = DEFAULT_PREVIEW_FRAME_CACHE_BYTES,
        max_frames_per_source: int = DEFAULT_PREVIEW_FRAMES_PER_SOURCE,
        decoder_version: int = PREVIEW_DECODER_IMPLEMENTATION_VERSION,
    ) -> None:
        for name, value in (
            ("max_bytes", max_bytes),
            ("max_frames_per_source", max_frames_per_source),
            ("decoder_version", decoder_version),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be positive")
        self._lock = RLock()
        self._max_bytes = max_bytes
        self._max_frames_per_source = max_frames_per_source
        self._decoder_version = decoder_version
        self._entries: OrderedDict[
            PreviewFrameCacheKey, _CachedPreviewFrame
        ] = OrderedDict()
        self._revisions: dict[str, str] = {}
        self._generations: dict[str, int] = {}
        self._bytes_used = 0
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._stale_generation_drops = 0
        self._revision_invalidations = 0

    @property
    def max_bytes(self) -> int:
        return self._max_bytes

    @property
    def max_frames_per_source(self) -> int:
        return self._max_frames_per_source

    @property
    def decoder_version(self) -> int:
        return self._decoder_version

    def declare_source(
        self,
        source_identity: str,
        media_revision: str,
        *,
        generation: int = 0,
    ) -> None:
        """Bind one source to its current media revision.

        A changed revision immediately drops every cached frame of that source,
        so stale pixels can never outlive the file they were decoded from.
        """

        if not isinstance(source_identity, str) or not source_identity:
            raise ValueError("source_identity must be a non-empty string")
        if not isinstance(media_revision, str) or not media_revision:
            raise ValueError("media_revision must be a non-empty string")
        with self._lock:
            current = self._revisions.get(source_identity)
            if current is not None and current != media_revision:
                self._drop_source_locked(source_identity)
                self._revision_invalidations += 1
            self._revisions[source_identity] = media_revision
            if generation > self._generations.get(source_identity, 0):
                self._generations[source_identity] = generation

    def declare_generation(
        self,
        source_identity: str,
        generation: int,
    ) -> None:
        """Record that a newer demand generation owns this source."""

        if isinstance(generation, bool) or not isinstance(generation, int):
            raise TypeError("generation must be an integer")
        if generation < 0:
            raise ValueError("generation must be non-negative")
        with self._lock:
            if generation > self._generations.get(source_identity, 0):
                self._generations[source_identity] = generation

    def current_generation(self, source_identity: str) -> int:
        with self._lock:
            return self._generations.get(source_identity, 0)

    def lookup(
        self,
        key: PreviewFrameCacheKey,
        *,
        generation: int,
    ) -> DecodedVideoFrame | None:
        """Return the cached frame for the exact identity, or ``None``.

        The revision is re-checked on every hit: a source whose revision moved
        on since the frame was stored is a miss, never a stale picture.
        """

        if not isinstance(key, PreviewFrameCacheKey):
            raise TypeError("key must be a PreviewFrameCacheKey")
        if isinstance(generation, bool) or not isinstance(generation, int):
            raise TypeError("generation must be an integer")
        with self._lock:
            if key.decoder_version != self._decoder_version:
                self._misses += 1
                return None
            revision = self._revisions.get(key.source_identity)
            if revision is None or revision != key.media_revision:
                self._misses += 1
                return None
            entry = self._entries.get(key)
            if entry is None:
                self._misses += 1
                return None
            self._entries.move_to_end(key)
            self._hits += 1
            return entry.frame

    def store(
        self,
        key: PreviewFrameCacheKey,
        frame: DecodedVideoFrame,
        *,
        generation: int,
    ) -> bool:
        """Cache one decoded frame; ``False`` when it was refused."""

        if not isinstance(key, PreviewFrameCacheKey):
            raise TypeError("key must be a PreviewFrameCacheKey")
        if not isinstance(frame, DecodedVideoFrame):
            raise TypeError("frame must be a DecodedVideoFrame")
        if isinstance(generation, bool) or not isinstance(generation, int):
            raise TypeError("generation must be an integer")
        if generation < 0:
            raise ValueError("generation must be non-negative")
        if key.decoder_version != self._decoder_version:
            return False
        with self._lock:
            revision = self._revisions.get(key.source_identity)
            if revision is None or revision != key.media_revision:
                return False
            if generation < self._generations.get(key.source_identity, 0):
                # A frame that was decoded for an older demand must never
                # overwrite the current demand's pixels.
                self._stale_generation_drops += 1
                return False
            byte_size = len(frame.payload)
            existing = self._entries.pop(key, None)
            if existing is not None:
                self._bytes_used -= existing.byte_size
            if byte_size > self._max_bytes:
                return False
            self._entries[key] = _CachedPreviewFrame(
                frame=frame,
                generation=generation,
                byte_size=byte_size,
            )
            self._bytes_used += byte_size
            self._evict_locked(key.source_identity)
            return key in self._entries

    def discard_source(self, source_identity: str) -> None:
        with self._lock:
            self._drop_source_locked(source_identity)
            self._revisions.pop(source_identity, None)
            self._generations.pop(source_identity, None)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._revisions.clear()
            self._generations.clear()
            self._bytes_used = 0

    def close(self) -> None:
        """Release every cached frame (tab close / shutdown)."""

        self.clear()

    def stats(self) -> PreviewFrameCacheStats:
        with self._lock:
            return PreviewFrameCacheStats(
                frames=len(self._entries),
                sources=len(self._revisions),
                bytes_used=self._bytes_used,
                byte_budget=self._max_bytes,
                hits=self._hits,
                misses=self._misses,
                evictions=self._evictions,
                stale_generation_drops=self._stale_generation_drops,
                revision_invalidations=self._revision_invalidations,
            )

    @property
    def byte_size(self) -> int:
        with self._lock:
            return self._bytes_used

    @property
    def frame_count(self) -> int:
        with self._lock:
            return len(self._entries)

    def _drop_source_locked(self, source_identity: str) -> None:
        stale_keys = [
            key
            for key in self._entries
            if key.source_identity == source_identity
        ]
        for key in stale_keys:
            entry = self._entries.pop(key)
            self._bytes_used -= entry.byte_size

    def _evict_locked(self, source_identity: str) -> None:
        source_keys = [
            key
            for key in self._entries
            if key.source_identity == source_identity
        ]
        while len(source_keys) > self._max_frames_per_source:
            self._pop_oldest_locked(source_keys.pop(0))
        while self._bytes_used > self._max_bytes and self._entries:
            self._pop_oldest_locked(next(iter(self._entries)))

    def _pop_oldest_locked(self, key: PreviewFrameCacheKey) -> None:
        entry = self._entries.pop(key, None)
        if entry is None:
            return
        self._bytes_used -= entry.byte_size
        self._evictions += 1


class PreviewVideoSession:
    """One open bound video stream decoded through a bounded native cursor.

    The session is not thread-safe: the owning worker serializes every call.
    """

    def __init__(
        self,
        *,
        native: Any,
        source: PreviewVideoSource,
        frame_cache: PreviewFrameCache | None = None,
        media_revision: str | None = None,
        raster_scale: Fraction = Fraction(1),
    ) -> None:
        self._native = native
        self._source = source
        self._frame_cache = frame_cache
        self._media_revision = media_revision
        self._raster_scale = raster_scale
        if frame_cache is not None:
            if not isinstance(frame_cache, PreviewFrameCache):
                raise TypeError(
                    "frame_cache must be a PreviewFrameCache or None"
                )
            if not isinstance(media_revision, str) or not media_revision:
                raise ValueError(
                    "a cached session requires a non-empty media_revision"
                )
            if not isinstance(raster_scale, Fraction) or raster_scale <= 0:
                raise ValueError("raster_scale must be a positive Fraction")
            frame_cache.declare_source(
                str(source.media_path),
                media_revision,
            )
        self._repeat_key: tuple[Fraction, int] | None = None
        self._repeat_frame: DecodedVideoFrame | None = None
        self._closed = False
        self._snapshot: tuple[int, int, int, int] | None = None

    @property
    def source(self) -> PreviewVideoSource:
        return self._source

    @property
    def closed(self) -> bool:
        if self._closed:
            return True
        native = self._native
        return native is None or bool(native.closed)

    @property
    def seek_count(self) -> int:
        """Explicit seek/flush operations executed by this session."""

        if self._snapshot is not None:
            return self._snapshot[0]
        native = self._native
        return 0 if native is None else int(native.seek_count)

    @property
    def decoded_frame_count(self) -> int:
        """Raw frames the decoder produced, including discarded lookahead."""

        if self._snapshot is not None:
            return self._snapshot[1]
        native = self._native
        return 0 if native is None else int(native.decoded_frame_count)

    @property
    def retained_raw_frame_count(self) -> int:
        """Raw frames held for the cursor and at most one forward lookahead."""

        if self._snapshot is not None:
            return self._snapshot[2]
        native = self._native
        return 0 if native is None else int(native.retained_raw_frame_count)

    @property
    def _converted_frame_count(self) -> int:
        """RGB24 conversions executed; a private observation for regression."""

        if self._snapshot is not None:
            return self._snapshot[3]
        native = self._native
        return 0 if native is None else int(native.converted_frame_count)

    def decode_at(
        self,
        source_time: Time,
        *,
        generation: int,
        cancelled: Callable[[], bool] | None = None,
    ) -> DecodedVideoFrame:
        """Return the exact frame selected at ``source_time`` source-local time.

        A new ``generation`` is a discontinuity: the previous sequential
        cursor and repeat-target cache are invalidated so the next request
        performs an explicit seek/flush instead of continuing stale state.
        """

        native = self._native
        if self._closed or native is None or bool(native.closed):
            raise _media_error(
                "media_session_closed",
                "Preview video session is closed",
            )
        if not isinstance(source_time, Time):
            raise TypeError("source_time must be a Time")
        if (
            isinstance(generation, bool)
            or not isinstance(generation, int)
            or generation < 0
        ):
            raise ValueError("generation must be a non-bool non-negative integer")
        target = source_time.to_fraction()
        if target < 0:
            raise _media_error(
                "media_time_out_of_range",
                f"Negative sample time is not supported: {target}",
            )
        repeat_key = (target, generation)
        if repeat_key == self._repeat_key and self._repeat_frame is not None:
            # The native repeat-target cache returns the same selected frame
            # without a seek or decode; keep one Python result object too.
            if cancelled is not None and cancelled():
                raise PreviewVideoDecodeCancelled()
            return self._repeat_frame
        cache_key = self._cache_key(target)
        if cache_key is not None:
            cached = self._frame_cache.lookup(  # type: ignore[union-attr]
                cache_key,
                generation=generation,
            )
            if cached is not None:
                if cancelled is not None and cancelled():
                    raise PreviewVideoDecodeCancelled()
                self._repeat_key = repeat_key
                self._repeat_frame = cached
                return cached
        module = _native_module()
        try:
            result = native.decode_at(
                target.numerator,
                target.denominator,
                generation=generation,
                cancelled=cancelled,
            )
        except module.NativeDecodeCancelled:
            raise PreviewVideoDecodeCancelled() from None
        except module.NativeMediaError as error:
            code, message, index = _native_error_parts(error)
            raise _media_error(
                code,
                message,
                container_stream_index=index,
            ) from None
        frame = DecodedVideoFrame(
            presentation_time=Time.seconds(
                Fraction(result.presentation_num, result.presentation_den)
            ),
            width=result.width,
            height=result.height,
            line_size=result.line_size,
            payload=result.payload,
        )
        self._repeat_key = repeat_key
        self._repeat_frame = frame
        if cache_key is not None:
            self._frame_cache.store(  # type: ignore[union-attr]
                cache_key,
                frame,
                generation=generation,
            )
        return frame

    def _cache_key(self, target: Fraction) -> PreviewFrameCacheKey | None:
        """The exact cache identity of this request, or ``None`` when unused."""

        if self._frame_cache is None or self._media_revision is None:
            return None
        return PreviewFrameCacheKey(
            source_identity=str(self._source.media_path),
            media_revision=self._media_revision,
            binding=self._source.binding,
            presentation_time=Time.seconds(target),
            raster_scale=self._raster_scale,
            decoder_version=PREVIEW_DECODER_IMPLEMENTATION_VERSION,
        )

    def close(self) -> None:
        if self._closed:
            return
        native = self._native
        self._closed = True
        if native is None:
            return
        self._snapshot = (
            int(native.seek_count),
            int(native.decoded_frame_count),
            int(native.retained_raw_frame_count),
            int(native.converted_frame_count),
        )
        native.close()
        # Release the unsendable native object on this (owner) thread so a
        # foreign thread's GC never drops it.
        self._native = None


def open_preview_video_session(
    source: PreviewVideoSource,
    *,
    forward_window: Time = _DEFAULT_FORWARD_WINDOW,
    cancel_token: PreviewVideoCancelToken | None = None,
    frame_cache: PreviewFrameCache | None = None,
    media_revision: str | None = None,
    raster_scale: Fraction = Fraction(1),
) -> PreviewVideoSession:
    """Open one persistent, strictly bound native video decode session.

    ``frame_cache`` is optional shared, revision-bound runtime state: a hit
    answers the exact source PTS from an earlier decode of the same source,
    binding, revision, raster scale and decoder implementation, without
    opening a decoder at all. The session never closes a shared cache.
    """

    if not isinstance(source, PreviewVideoSource):
        raise TypeError("source must be a PreviewVideoSource")
    if not isinstance(forward_window, Time) or forward_window <= Time.zero():
        raise ValueError("forward_window must be a positive Time")
    if frame_cache is not None and not isinstance(frame_cache, PreviewFrameCache):
        raise TypeError("frame_cache must be a PreviewFrameCache or None")
    if frame_cache is None and media_revision is not None:
        raise ValueError("media_revision requires a frame_cache")
    if not isinstance(raster_scale, Fraction) or raster_scale <= 0:
        raise ValueError("raster_scale must be a positive Fraction")
    if cancel_token is not None and not isinstance(
        cancel_token, PreviewVideoCancelToken
    ):
        raise TypeError(
            "cancel_token must be a PreviewVideoCancelToken or None"
        )
    media_path = source.media_path
    if not media_path.exists():
        raise _media_error(
            "media_file_missing",
            f"Media file does not exist: {media_path}",
        )
    if not media_path.is_file():
        raise _media_error(
            "media_not_file",
            f"Media path is not a file: {media_path}",
        )
    module = load_native_module()
    binding = source.binding
    window = forward_window.to_fraction()
    try:
        native = module.NativeVideoSourceSession(
            str(media_path),
            binding.container_stream_index,
            binding.kind.value,
            binding.format_stream_id,
            window.numerator,
            window.denominator,
            cancel_token=None if cancel_token is None else cancel_token._native,
        )
    except module.NativeMediaError as error:
        code, message, index = _native_error_parts(error)
        raise _media_error(code, message, container_stream_index=index) from None
    return PreviewVideoSession(
        native=native,
        source=source,
        frame_cache=frame_cache,
        media_revision=media_revision,
        raster_scale=raster_scale,
    )


def _native_module() -> ModuleType:
    return load_native_module()


def _native_error_parts(error: BaseException) -> tuple[str, str, int | None]:
    args = getattr(error, "args", ())
    code = str(args[0]) if len(args) > 0 else "media_decode_failed"
    message = str(args[1]) if len(args) > 1 else code
    index = args[2] if len(args) > 2 else None
    if isinstance(index, bool) or not isinstance(index, int):
        index = None
    return code, message, index


__all__ = [
    "DEFAULT_PREVIEW_FRAMES_PER_SOURCE",
    "DEFAULT_PREVIEW_FRAME_CACHE_BYTES",
    "DecodedVideoFrame",
    "PREVIEW_DECODER_IMPLEMENTATION_VERSION",
    "PreviewFrameCache",
    "PreviewFrameCacheKey",
    "PreviewFrameCacheStats",
    "PreviewVideoCancelToken",
    "PreviewVideoDecodeCancelled",
    "PreviewVideoSession",
    "PreviewVideoSource",
    "open_preview_video_session",
]
