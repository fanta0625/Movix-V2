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

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from typing import Any

from movix.core import ContainerStreamBinding, StreamKind, Time

from ._native import load_native_module
from .errors import _media_error


_DEFAULT_FORWARD_WINDOW = Time(1, 1)
"""Largest forward PTS gap decoded sequentially before an explicit seek."""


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


class PreviewVideoSession:
    """One open bound video stream decoded through a bounded native cursor.

    The session is not thread-safe: the owning worker serializes every call.
    """

    def __init__(
        self,
        *,
        native: Any,
        source: PreviewVideoSource,
    ) -> None:
        self._native = native
        self._source = source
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
        return frame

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
) -> PreviewVideoSession:
    """Open one persistent, strictly bound native video decode session."""

    if not isinstance(source, PreviewVideoSource):
        raise TypeError("source must be a PreviewVideoSource")
    if not isinstance(forward_window, Time) or forward_window <= Time.zero():
        raise ValueError("forward_window must be a positive Time")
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
    return PreviewVideoSession(native=native, source=source)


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
    "DecodedVideoFrame",
    "PreviewVideoCancelToken",
    "PreviewVideoDecodeCancelled",
    "PreviewVideoSession",
    "PreviewVideoSource",
    "open_preview_video_session",
]
