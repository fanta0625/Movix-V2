"""Persistent, strictly bound PyAV video decode sessions for Program Preview.

The session keeps one container/stream open and decodes forward in PTS order
for sequential Program demand.  Only generation discontinuity, a backward or
far-forward target, or explicit invalidation executes a seek/flush.  It only
knows the physical source, the saved video binding, and exact source-local
time; it never resolves Timeline, Clip, Track, or Transition semantics.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from movix.core import ContainerStreamBinding, StreamKind, Time

from ._pyav import _load_pyav, _open_input
from .errors import _media_error
from .playback_audio import select_bound_pyav_stream


_VIDEO_FRAME_PIXEL_FORMAT = "rgb24"
"""Raw interleaved pixel format the decoder hands to the presentation layer."""

_DEFAULT_FORWARD_WINDOW = Time(1, 1)
"""Largest forward PTS gap decoded sequentially before an explicit seek."""


class PreviewVideoDecodeCancelled(Exception):
    """Cooperative cancellation marker; never surfaced as a media failure."""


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
class _RawVideoFrame:
    """A decoder-owned frame plus its exact source-local PTS, not yet converted."""

    frame: Any
    presentation_time: Fraction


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
    """One open bound video stream decoded through a bounded C++-style cursor.

    The session is not thread-safe: the owning worker serializes every call.
    """

    def __init__(
        self,
        *,
        av: Any,
        source: PreviewVideoSource,
        container: Any,
        stream: Any,
        time_base: Fraction,
        start_timestamp: int,
        forward_window: Time,
    ) -> None:
        self._av = av
        self._source = source
        self._container = container
        self._stream = stream
        self._time_base = time_base
        self._start_timestamp = start_timestamp
        self._forward_window = forward_window
        self._closed = False
        self._decode_iter: Any | None = None
        self._seek_count = 0
        self._decoded_frame_count = 0
        self._active_generation: int | None = None
        self._last_target: Fraction | None = None
        self._last_result: DecodedVideoFrame | None = None
        self._cursor: _RawVideoFrame | None = None
        self._cursor_decoded: DecodedVideoFrame | None = None
        self._lookahead: _RawVideoFrame | None = None

    @property
    def source(self) -> PreviewVideoSource:
        return self._source

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def seek_count(self) -> int:
        """Explicit seek/flush operations executed by this session."""

        return self._seek_count

    @property
    def decoded_frame_count(self) -> int:
        """Raw frames the decoder produced, including discarded lookahead."""

        return self._decoded_frame_count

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

        if self._closed:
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
        is_cancelled = cancelled or _never_cancelled
        _check_cancelled(is_cancelled)

        if generation != self._active_generation:
            self._invalidate_sequence(generation)

        if self._last_target == target and self._last_result is not None:
            return self._last_result

        if self._needs_seek(target):
            self._seek(target)

        selected = self._scan_to(target, is_cancelled)
        if selected is None:
            raise _media_error(
                "media_frame_unavailable",
                "No video frame is available at sample time "
                f"{target}: {self._source.media_path}",
            )
        self._last_target = target
        self._last_result = selected
        return selected

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._decode_iter = None
        self._last_result = None
        self._cursor = None
        self._cursor_decoded = None
        self._lookahead = None
        try:
            self._container.close()
        finally:
            self._container = None

    def _invalidate_sequence(self, generation: int) -> None:
        """Drop cursor/lookahead/repeat cache for a discontinuous generation."""

        self._active_generation = generation
        self._last_target = None
        self._last_result = None
        self._cursor = None
        self._cursor_decoded = None
        self._lookahead = None

    def _needs_seek(self, target: Fraction) -> bool:
        if self._cursor is None:
            return True
        cursor_time = self._cursor.presentation_time
        if target < cursor_time:
            return True
        return target - cursor_time > self._forward_window.to_fraction()

    def _scan_to(
        self,
        target: Fraction,
        is_cancelled: Callable[[], bool],
    ) -> DecodedVideoFrame | None:
        while True:
            _check_cancelled(is_cancelled)
            raw = self._take_raw()
            if raw is None:
                return self._decoded_cursor()
            # Re-check after the blocking decode read and before selecting or
            # converting the frame: a superseded request must not publish or
            # spend RGB conversion on a stale frame.  The already-consumed raw
            # frame is retained as lookahead so the decoder's forward progress
            # is not lost; the next call resumes from it instead of wrongly
            # returning an older cursor frame.
            if is_cancelled():
                self._lookahead = raw
                raise PreviewVideoDecodeCancelled()
            if raw.presentation_time >= target:
                if raw.presentation_time == target or self._cursor is None:
                    self._set_cursor(raw)
                    _check_cancelled(is_cancelled)
                    return self._decoded_cursor()
                self._lookahead = raw
                _check_cancelled(is_cancelled)
                return self._decoded_cursor()
            self._set_cursor(raw)

    def _decoded_cursor(self) -> DecodedVideoFrame | None:
        cursor = self._cursor
        if cursor is None:
            return None
        if self._cursor_decoded is None:
            self._cursor_decoded = _to_decoded_frame(
                cursor.frame,
                cursor.presentation_time,
            )
        return self._cursor_decoded

    def _set_cursor(self, raw: _RawVideoFrame) -> None:
        self._cursor = raw
        self._cursor_decoded = None

    def _take_raw(self) -> _RawVideoFrame | None:
        if self._lookahead is not None:
            raw = self._lookahead
            self._lookahead = None
            return raw
        return self._read_raw_next()

    def _read_raw_next(self) -> _RawVideoFrame | None:
        if self._decode_iter is None:
            self._decode_iter = iter(self._container.decode(self._stream))
        while True:
            try:
                frame = next(self._decode_iter)
            except StopIteration:
                return None
            except (OSError, self._av.error.FFmpegError) as error:
                raise _media_error(
                    "media_decode_failed",
                    "Unable to decode media file "
                    f"{self._source.media_path}: {error}",
                ) from error
            except Exception as error:  # decoder/library failures are media failures
                raise _media_error(
                    "media_decode_failed",
                    "Unable to decode media file "
                    f"{self._source.media_path}: {error}",
                ) from error
            self._decoded_frame_count += 1
            presentation_time = _frame_source_time(
                frame,
                start_timestamp=self._start_timestamp,
                time_base=self._time_base,
            )
            if presentation_time is None:
                continue
            return _RawVideoFrame(frame, presentation_time)

    def _seek(self, target: Fraction) -> None:
        seek_timestamp = self._start_timestamp + _floor_fraction(
            target / self._time_base
        )
        try:
            self._container.seek(
                seek_timestamp,
                backward=True,
                any_frame=False,
                stream=self._stream,
            )
        except (OSError, self._av.error.FFmpegError) as error:
            raise _media_error(
                "media_seek_failed",
                "Unable to seek media file "
                f"{self._source.media_path}: {error}",
            ) from error
        self._seek_count += 1
        self._decode_iter = None
        self._last_target = None
        self._last_result = None
        self._cursor = None
        self._cursor_decoded = None
        self._lookahead = None


def open_preview_video_session(
    source: PreviewVideoSource,
    *,
    forward_window: Time = _DEFAULT_FORWARD_WINDOW,
) -> PreviewVideoSession:
    """Open one persistent, strictly bound video decode session."""

    if not isinstance(source, PreviewVideoSource):
        raise TypeError("source must be a PreviewVideoSource")
    if not isinstance(forward_window, Time) or forward_window <= Time.zero():
        raise ValueError("forward_window must be a positive Time")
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
    av = _load_pyav()
    container = _open_input(av, media_path, error_code="media_open_failed")
    try:
        stream = select_bound_pyav_stream(container, source.binding)
        time_base = _stream_time_base(stream, source.binding)
        start_timestamp = getattr(stream, "start_time", None)
        if isinstance(start_timestamp, bool) or not isinstance(
            start_timestamp, int
        ):
            start_timestamp = 0
        return PreviewVideoSession(
            av=av,
            source=source,
            container=container,
            stream=stream,
            time_base=time_base,
            start_timestamp=start_timestamp,
            forward_window=forward_window,
        )
    except BaseException:
        container.close()
        raise


def _frame_source_time(
    frame: Any,
    *,
    start_timestamp: int,
    time_base: Fraction,
) -> Fraction | None:
    pts = getattr(frame, "pts", None)
    frame_time_base = getattr(frame, "time_base", None)
    if pts is None or frame_time_base is None:
        return None
    return (
        Fraction(pts) * Fraction(frame_time_base)
        - Fraction(start_timestamp) * time_base
    )


def _to_decoded_frame(frame: Any, presentation_time: Fraction) -> DecodedVideoFrame:
    try:
        rgb = frame.reformat(format=_VIDEO_FRAME_PIXEL_FORMAT)
    except Exception as error:
        raise _media_error(
            "media_image_conversion_failed",
            f"Decoded video frame could not be converted: {error}",
        ) from error
    plane = rgb.planes[0]
    return DecodedVideoFrame(
        presentation_time=Time.seconds(presentation_time),
        width=rgb.width,
        height=rgb.height,
        line_size=plane.line_size,
        payload=bytes(plane),
    )


def _stream_time_base(stream: Any, binding: ContainerStreamBinding) -> Fraction:
    value = getattr(stream, "time_base", None)
    try:
        result = Fraction(value)
    except (TypeError, ValueError, ZeroDivisionError) as error:
        raise _media_error(
            "media_timing_unavailable",
            "Bound video stream has no usable time base",
            container_stream_index=binding.container_stream_index,
        ) from error
    if result <= 0:
        raise _media_error(
            "media_timing_unavailable",
            "Bound video stream time base must be positive",
            container_stream_index=binding.container_stream_index,
        )
    return result


def _floor_fraction(value: Fraction) -> int:
    return value.numerator // value.denominator


def _check_cancelled(cancelled: Callable[[], bool]) -> None:
    if cancelled():
        raise PreviewVideoDecodeCancelled()


def _never_cancelled() -> bool:
    return False


__all__ = [
    "DecodedVideoFrame",
    "PreviewVideoDecodeCancelled",
    "PreviewVideoSession",
    "PreviewVideoSource",
    "open_preview_video_session",
]
