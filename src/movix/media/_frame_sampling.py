"""Shared bounded video frame sampling used by real media consumers.

This module owns the one implementation that turns an Asset presentation time
into an exact decoded, display-transformed RGB frame for a bound physical video
stream. Both the representative thumbnail owner and the Timeline filmstrip
owner consume it, so their frame-selection semantics cannot drift apart.

It is private to ``movix.media``: it holds no consumer state, no cache and no
policy. Callers decide density, budget, scheduling and acceptance.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import os
from pathlib import Path
from stat import S_ISREG
from threading import Event
from types import ModuleType
from typing import Any

from movix.core import (
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
    VideoDisplayTransform,
)

from ._decode_budget import apply_background_decode_budget
from ._pyav import (
    _display_transform,
    _frame_display_matrix,
    _frame_presentation_time,
    _load_pyav,
    _stream_header,
)
from .errors import _media_error
from .playback_audio import select_bound_pyav_stream


class SampleDecodeCancelled(Exception):
    """Internal cooperative cancellation marker for media sampling."""


SAMPLE_DECODE_FILE_PROXY = "proxy"
"""Decode file kinds the shared sampler can read."""


@dataclass(frozen=True, slots=True)
class SampleDecodeFile:
    """A verified derived file that stands in for one bound video stream.

    A proxy is decoded with exactly the same frame-selection and display
    transform implementation as the original media; only the physical file, its
    stat identity and its probed stream facts differ. Every field here comes
    from the proxy owner's published metadata (facts) plus the file stat taken
    when the binding was resolved, so a replaced or truncated payload is
    rejected before pixels are used and re-checked after they are produced.
    """

    path: Path
    kind: str
    byte_size: int
    modified_time_ns: int
    coded_width_pixels: int
    coded_height_pixels: int
    pixel_aspect_ratio: Fraction
    first_presentation_time: Time
    duration: Time | None
    frame_rate: FrameRate | None
    display_transform: VideoDisplayTransform
    file_identity: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", Path(self.path))
        if not isinstance(self.kind, str) or not self.kind:
            raise ValueError("kind must be a non-empty string")
        for name in ("byte_size", "modified_time_ns"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
        if self.byte_size < 1:
            raise ValueError("byte_size must be positive")
        for name in ("coded_width_pixels", "coded_height_pixels"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be positive")
        if (
            not isinstance(self.pixel_aspect_ratio, Fraction)
            or self.pixel_aspect_ratio <= 0
        ):
            raise ValueError("pixel_aspect_ratio must be a positive Fraction")
        if not isinstance(self.first_presentation_time, Time):
            raise TypeError("first_presentation_time must be a Time")
        if self.duration is not None and not isinstance(self.duration, Time):
            raise TypeError("duration must be a Time or None")
        if self.frame_rate is not None and not isinstance(
            self.frame_rate, FrameRate
        ):
            raise TypeError("frame_rate must be a FrameRate or None")
        if not isinstance(self.display_transform, VideoDisplayTransform):
            raise TypeError(
                "display_transform must be a VideoDisplayTransform"
            )
        if self.file_identity is not None and (
            not isinstance(self.file_identity, str) or not self.file_identity
        ):
            raise ValueError("file_identity must be None or a non-empty string")


@dataclass(frozen=True, slots=True)
class VideoSampleSource:
    """Immutable identity of one bound video stream to sample.

    ``decode_file`` is set only when the pixels must come from a verified
    derived file (a runtime proxy) instead of the original Asset path. The
    original ``target``/``revision_signature`` stay the engineering identity of
    the media in both cases.
    """

    target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding
    revision_signature: ExpectedMediaBaseline
    presentation_offset: Time
    display_transform: VideoDisplayTransform
    decode_file: SampleDecodeFile | None = None

    def __post_init__(self) -> None:
        if self.decode_file is not None and not isinstance(
            self.decode_file, SampleDecodeFile
        ):
            raise TypeError("decode_file must be a SampleDecodeFile or None")


@dataclass(frozen=True, slots=True)
class DecodedVideoSample:
    """One decoded frame with its real presentation time and display pixels."""

    source_presentation_time: Time
    width_pixels: int
    height_pixels: int
    rgb_bytes: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.source_presentation_time, Time):
            raise TypeError("source_presentation_time must be a Time")
        if self.width_pixels <= 0 or self.height_pixels <= 0:
            raise ValueError("decoded sample dimensions must be positive")
        expected = self.width_pixels * self.height_pixels * 3
        if len(self.rgb_bytes) != expected:
            raise ValueError("rgb_bytes must contain exactly RGB24 pixels")


class VideoSampleDecoder:
    """One bound video stream that can decode exact presentation times.

    The decoder validates the physical stream facts against the accepted
    observation signature once, then resolves each requested source time to the
    frame that actually covers it (never silently snapping to a nearby I-frame
    or GOP start). Callers own the cancel event and must close the decoder.

    Requests that continue forward from the current decode position are served
    by continuing the same decode run instead of seeking again, but only while
    the estimated frames to skip stay within the measured cost of the previous
    seek. That keeps short-GOP media on the cheaper seek path while long-GOP
    media no longer re-decodes a whole GOP per sample. Whichever path runs, the
    selected frame is the same one the seek path would return.
    """

    def __init__(
        self,
        source: VideoSampleSource,
        cancel_event: Event,
    ) -> None:
        if not isinstance(source, VideoSampleSource):
            raise TypeError("source must be a VideoSampleSource")
        if not isinstance(cancel_event, Event):
            raise TypeError("cancel_event must be an Event")
        self._source = source
        self._cancel_event = cancel_event
        self._av: ModuleType | None = None
        self._container: Any | None = None
        self._signature: Any | None = None
        self._header: Any | None = None
        self._closed = False
        # Forward-continuation state. See ``decode_at`` for the exact policy.
        self._frames: Any | None = None
        self._pending: tuple[Any, Time] | None = None
        self._previous: tuple[Any, Time] | None = None
        self._last_target: Time | None = None
        self._frames_since_seek = 0
        self._seek_cost_frames: int | None = None
        self._exhausted = False
        self._mean_frame_interval: Fraction | None = None
        self._last_decoded_time: Fraction | None = None
        decode_file = source.decode_file
        path = (
            _path_from_target(source.target)
            if decode_file is None
            else decode_file.path
        )
        _check_cancelled(cancel_event)
        before = _stat_regular_file(path)
        if decode_file is None:
            _ensure_revision(source.revision_signature, before)
        else:
            _ensure_decode_file(decode_file, before)
        av = _load_pyav()
        container = _open_input(av, path)
        self._av = av
        self._container = container
        try:
            _check_cancelled(cancel_event)
            if decode_file is None:
                stream = select_bound_pyav_stream(container, source.binding)
            else:
                stream = _select_decode_file_video_stream(container, source)
            # Sparse timeline samples must decode the intervening GOP. The
            # shared background budget keeps long 4K GOPs from running serially
            # without letting a thumbnail worker claim the cores Preview needs.
            apply_background_decode_budget(stream)
            header = _stream_header(stream)
            if decode_file is None:
                signature = _signature_for_binding(
                    source.revision_signature,
                    source.binding,
                )
                if signature is None:
                    raise _media_error(
                        "media_binding_mismatch",
                        "Requested video stream is absent from fresh "
                        "observation",
                        container_stream_index=(
                            source.binding.container_stream_index
                        ),
                    )
                _validate_current_stream(header, signature, source.binding)
            else:
                signature = decode_file
                _validate_decode_file_stream(
                    header, decode_file, source.binding,
                )
            if header.time_base is None:
                raise _media_error(
                    "media_timing_unavailable",
                    "Bound video stream has no usable time base",
                    container_stream_index=(
                        source.binding.container_stream_index
                    ),
                )
            self._stream = stream
            self._signature = signature
            self._header = header
            self._path = path
        except BaseException:
            container.close()
            self._container = None
            raise

    @property
    def source(self) -> VideoSampleSource:
        return self._source

    def use_cancel_event(self, cancel_event: Event) -> None:
        """Rebind the cooperative cancel port of a single-owner decoder.

        A decoder is only ever used by one work at a time; rebinding lets a
        caller-owned pool hand the same open container to a later work without
        inheriting the previous work's cancellation.
        """

        if not isinstance(cancel_event, Event):
            raise TypeError("cancel_event must be an Event")
        self._cancel_event = cancel_event

    @property
    def coded_width_pixels(self) -> int:
        return int(self._signature.coded_width_pixels)

    @property
    def cancel_event(self) -> Event:
        return self._cancel_event

    @property
    def coded_height_pixels(self) -> int:
        return int(self._signature.coded_height_pixels)

    @property
    def pixel_aspect_ratio(self) -> Fraction:
        return self._signature.pixel_aspect_ratio

    def decode_at(self, source_time: Time) -> DecodedVideoSample:
        """Decode the frame covering one Asset presentation time."""

        if self._closed or self._container is None:
            raise RuntimeError("video sample decoder is closed")
        if not isinstance(source_time, Time) or source_time < Time.zero():
            raise ValueError("source_time must be a non-negative Time")
        cancel_event = self._cancel_event
        _check_cancelled(cancel_event)
        if not self._continues_forward(source_time):
            self._seek_to(source_time)
        selected_frame, selected_time = self._select_frame(source_time)
        if selected_frame is None or selected_time is None:
            raise _media_error(
                "media_frame_unavailable",
                "Bound video stream has no frame at the requested time",
                container_stream_index=(
                    self._source.binding.container_stream_index
                ),
            )
        self._last_target = source_time
        return self._sample_from_frame(selected_frame, selected_time)

    def decode_keyframe_preview(self, source_time: Time) -> DecodedVideoSample:
        """Return a nearby sync frame, never an accurate covering sample.

        Discard policy is restored before reuse. The next accurate request must
        seek afresh: a keyframe-only iterator cannot prove frame coverage.
        """
        if self._closed or self._container is None:
            raise RuntimeError("video sample decoder is closed")
        if not isinstance(source_time, Time) or source_time < Time.zero():
            raise ValueError("source_time must be a non-negative Time")
        _check_cancelled(self._cancel_event)
        context = self._stream.codec_context
        previous_policy = context.skip_frame
        try:
            context.skip_frame = "NONKEY"
            self._seek_to(source_time)
            for frame in self._frames:
                _check_cancelled(self._cancel_event)
                if not frame.key_frame:
                    continue
                pts = _frame_presentation_time(frame)
                if pts is None:
                    continue
                selected_time = Time.seconds(
                    pts - self._signature.first_presentation_time.to_fraction()
                    + self._source.presentation_offset.to_fraction()
                )
                if selected_time < Time.zero():
                    continue
                return self._sample_from_frame(frame, selected_time)
            raise _media_error(
                "media_frame_unavailable", "No keyframe preview is available"
            )
        finally:
            context.skip_frame = previous_policy
            self._last_target = None
            self._frames = None
            self._previous = None
            self._pending = None

    def _sample_from_frame(
        self, selected_frame: object, selected_time: Time,
    ) -> DecodedVideoSample:
        signature = self._signature
        cancel_event = self._cancel_event
        rgb_bytes, width, height = _frame_to_rgb_bytes(selected_frame)
        if (
            width != signature.coded_width_pixels
            or height != signature.coded_height_pixels
        ):
            raise _media_error(
                "media_stream_fact_changed",
                "Decoded video dimensions differ from fresh observation",
                container_stream_index=(
                    self._source.binding.container_stream_index
                ),
            )
        transformed, transformed_width, transformed_height = _transform_rgb(
            rgb_bytes,
            width,
            height,
            self._source.display_transform,
            cancel_event,
        )
        return DecodedVideoSample(
            source_presentation_time=selected_time,
            width_pixels=transformed_width,
            height_pixels=transformed_height,
            rgb_bytes=transformed,
        )

    def _continues_forward(self, source_time: Time) -> bool:
        """Whether the current decode run can serve this request in place.

        Continuing never changes which frame is selected; it only avoids
        re-decoding a GOP. It is used when the request is not behind the current
        position and the estimated frames to skip stay within the measured cost
        of the previous seek. Without a frame-rate or timing estimate the
        decoder keeps the conservative seek path.
        """

        if self._frames is None or self._exhausted:
            return False
        if self._last_target is None or source_time < self._last_target:
            return False
        position = self._position_time()
        if position is None:
            return False
        gap = source_time.to_fraction() - position.to_fraction()
        if gap <= 0:
            return True
        seconds_per_frame = self._seconds_per_frame()
        if seconds_per_frame is None or seconds_per_frame <= 0:
            return False
        frames_to_skip = gap / seconds_per_frame
        seek_cost = self._seek_cost_frames
        if seek_cost is None:
            return False
        return frames_to_skip <= seek_cost

    def _position_time(self) -> Time | None:
        """Latest source time already decoded by the current decode run."""

        pending = self._pending
        previous = self._previous
        if pending is not None and previous is not None:
            return pending[1] if pending[1] >= previous[1] else previous[1]
        if pending is not None:
            return pending[1]
        if previous is not None:
            return previous[1]
        return None

    def _seconds_per_frame(self) -> Fraction | None:
        """Best available source seconds per frame for a skip estimate."""

        frame_rate = self._signature.frame_rate
        if frame_rate is not None:
            return frame_rate.frame_duration.to_fraction()
        return self._mean_frame_interval

    def _seek_to(self, source_time: Time) -> None:
        """Start a new decode run at the seek point covering ``source_time``."""

        signature = self._signature
        header = self._header
        container = self._container
        stream = self._stream
        first_presentation = signature.first_presentation_time.to_fraction()
        target_physical_time = (
            first_presentation
            + source_time.to_fraction()
            - self._source.presentation_offset.to_fraction()
        )
        time_base = header.time_base
        stream_start_timestamp = (
            stream.start_time
            if isinstance(stream.start_time, int)
            and not isinstance(stream.start_time, bool)
            else 0
        )
        stream_start_time = Fraction(stream_start_timestamp) * time_base
        seek_timestamp = stream_start_timestamp + _floor_fraction(
            (target_physical_time - stream_start_time) / time_base
        )
        try:
            container.seek(
                seek_timestamp,
                backward=True,
                any_frame=False,
                stream=stream,
            )
        except (OSError, self._av.error.FFmpegError) as error:
            raise _media_error(
                "media_seek_failed",
                "Video sample seek failed",
                container_stream_index=(
                    self._source.binding.container_stream_index
                ),
            ) from error
        self._frames = container.decode(stream)
        self._pending = None
        self._previous = None
        self._frames_since_seek = 0
        self._seek_cost_frames = None
        self._exhausted = False

    def _select_frame(
        self,
        source_time: Time,
    ) -> tuple[Any | None, Time | None]:
        """Select the frame covering ``source_time`` from the current run.

        Selection semantics are identical to a fresh ``seek`` + forward decode:
        the result is the last frame whose presentation time is at or before the
        request, or the first frame after it when no such frame exists.
        """

        cancel_event = self._cancel_event
        first_presentation = (
            self._signature.first_presentation_time.to_fraction()
        )
        offset = self._source.presentation_offset.to_fraction()
        previous = self._previous
        pending = self._pending
        selected: tuple[Any, Time] | None = None
        if (
            previous is not None
            and previous[1] == source_time
            and pending is None
        ):
            # Already decoded and nothing later has been read yet.
            self._record_seek_cost()
            return previous
        if pending is not None and pending[1] == source_time:
            self._previous = pending
            self._pending = None
            self._record_seek_cost()
            return pending
        if pending is not None:
            if pending[1] > source_time:
                if previous is not None and previous[1] <= source_time:
                    self._record_seek_cost()
                    return previous
                # The lookahead frame is the first frame at or after the
                # request: it is selected exactly like a seek would select it.
                self._record_seek_cost()
                return pending
            previous = pending
            self._pending = None
        assert self._frames is not None
        try:
            for frame in self._frames:
                _check_cancelled(cancel_event)
                self._frames_since_seek += 1
                physical_time = _frame_presentation_time(frame)
                if physical_time is None:
                    continue
                frame_source_time = Time.seconds(
                    physical_time - first_presentation + offset
                )
                self._record_frame_interval(physical_time, offset)
                if frame_source_time < source_time:
                    previous = (frame, frame_source_time)
                    continue
                if frame_source_time == source_time:
                    selected = (frame, frame_source_time)
                    previous = selected
                elif previous is not None:
                    selected = previous
                    self._pending = (frame, frame_source_time)
                else:
                    selected = (frame, frame_source_time)
                    self._pending = (frame, frame_source_time)
                break
        except (OSError, self._av.error.FFmpegError) as error:
            raise _media_error(
                "media_decode_failed",
                "Video sample frame decode failed",
                container_stream_index=(
                    self._source.binding.container_stream_index
                ),
            ) from error
        else:
            if selected is None:
                self._exhausted = True
                # The last frame at or before the request covers it; the
                # previous code path folded any lookahead frame into
                # ``previous`` already.
                selected = previous
        self._previous = previous
        self._record_seek_cost()
        if selected is None:
            return (None, None)
        return selected

    def _record_seek_cost(self) -> None:
        """Freeze the frame cost of the seek that started this decode run."""

        if self._seek_cost_frames is None:
            self._seek_cost_frames = max(self._frames_since_seek, 1)

    def _record_frame_interval(
        self,
        physical_time: Fraction,
        offset: Fraction,
    ) -> None:
        """Track a running source-frame interval for unknown cadence."""

        current = physical_time + offset
        last = self._last_decoded_time
        self._last_decoded_time = current
        if last is None:
            return
        delta = current - last
        if delta <= 0:
            return
        mean = self._mean_frame_interval
        self._mean_frame_interval = (
            delta if mean is None else (mean + delta) / 2
        )

    def ensure_revision_current(self) -> None:
        """Re-check the file revision after work completes."""

        if self._closed:
            raise RuntimeError("video sample decoder is closed")
        stat_result = _stat_regular_file(self._path)
        decode_file = self._source.decode_file
        if decode_file is None:
            _ensure_revision(self._source.revision_signature, stat_result)
            return
        _ensure_decode_file(decode_file, stat_result)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._frames = None
        self._pending = None
        self._previous = None
        container = self._container
        self._container = None
        if container is not None:
            container.close()

    def validate_first_frame(self) -> None:
        """Validate the first decodable frame against the observation."""

        if self._closed or self._container is None:
            raise RuntimeError("video sample decoder is closed")
        try:
            first_frame = next(self._container.decode(self._stream))
        except StopIteration as error:
            raise _media_error(
                "media_frame_unavailable",
                "Bound video stream has no decodable frame",
                container_stream_index=(
                    self._source.binding.container_stream_index
                ),
            ) from error
        except (OSError, self._av.error.FFmpegError) as error:
            raise _media_error(
                "media_decode_failed",
                "Bound video stream could not be decoded",
                container_stream_index=(
                    self._source.binding.container_stream_index
                ),
            ) from error
        _check_cancelled(self._cancel_event)
        _validate_first_frame(
            first_frame,
            self._header,
            self._signature,
            self._source.binding,
        )
        # The first-frame probe consumed the decoder's first output, so any
        # later positional request must start from a fresh seek.
        self._frames = None
        self._pending = None
        self._previous = None
        self._exhausted = False

    def __enter__(self) -> VideoSampleDecoder:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def _stat_regular_file(path: Path) -> os.stat_result:
    try:
        result = path.stat()
    except FileNotFoundError as error:
        raise _media_error(
            "media_file_missing",
            "Media sample file is missing",
        ) from error
    except PermissionError as error:
        raise _media_error(
            "media_access_denied",
            "Media sample file is inaccessible",
        ) from error
    except OSError as error:
        raise _media_error(
            "media_open_failed",
            "Media sample file could not be inspected",
        ) from error
    if not S_ISREG(result.st_mode):
        raise _media_error(
            "media_not_file",
            "Media sample target is not a file",
        )
    return result


def _validate_current_stream(
    header: Any,
    signature: Any,
    binding: ContainerStreamBinding,
) -> None:
    if header.container_stream_index != binding.container_stream_index:
        raise _media_error(
            "media_binding_mismatch",
            "Selected physical stream index differs from the saved binding",
            container_stream_index=binding.container_stream_index,
        )
    if header.stream_type != StreamKind.VIDEO.value:
        raise _media_error(
            "media_binding_kind_mismatch",
            "Selected physical stream is not video",
            container_stream_index=binding.container_stream_index,
        )
    if header.format_stream_id != signature.format_stream_id:
        raise _media_error(
            "media_binding_mismatch",
            "Selected physical stream ID differs from fresh observation",
            container_stream_index=binding.container_stream_index,
        )
    if header.time_base != signature.time_base:
        raise _media_error(
            "media_stream_fact_changed",
            "Selected physical stream time base differs from fresh observation",
            container_stream_index=binding.container_stream_index,
        )
    if header.start_time is not None:
        header_start = Time.seconds(
            Fraction(header.start_time) * header.time_base
        )
        if header_start != signature.first_presentation_time:
            raise _media_error(
                "media_stream_fact_changed",
                "Selected physical stream start differs from fresh observation",
                container_stream_index=binding.container_stream_index,
            )
    for field_name in (
        "coded_width_pixels",
        "coded_height_pixels",
        "pixel_aspect_ratio",
    ):
        if getattr(header, field_name) != getattr(signature, field_name):
            raise _media_error(
                "media_stream_fact_changed",
                "Selected physical stream dimensions differ from fresh "
                "observation",
                container_stream_index=binding.container_stream_index,
            )
    actual_duration = None
    if header.duration is not None:
        actual_duration = Time.seconds(
            Fraction(header.duration) * header.time_base
        )
    if actual_duration != signature.duration:
        raise _media_error(
            "media_stream_fact_changed",
            "Selected physical stream duration differs from fresh observation",
            container_stream_index=binding.container_stream_index,
        )


def _validate_first_frame(
    frame: Any,
    header: Any,
    signature: Any,
    binding: ContainerStreamBinding,
) -> None:
    matrix = _frame_display_matrix(frame, binding.container_stream_index)
    actual_transform, _diagnostics = _display_transform(
        matrix,
        header.metadata,
        binding.container_stream_index,
    )
    if actual_transform != signature.display_transform:
        raise _media_error(
            "media_stream_fact_changed",
            "Video display transform differs from fresh observation",
            container_stream_index=binding.container_stream_index,
        )
    if header.start_time is None:
        first_time = _frame_presentation_time(frame)
        if (
            first_time is None
            or Time.seconds(first_time) != signature.first_presentation_time
        ):
            raise _media_error(
                "media_timing_unavailable",
                "Video first presentation time differs from fresh observation",
                container_stream_index=binding.container_stream_index,
            )


def _frame_to_rgb_bytes(frame: Any) -> tuple[bytes, int, int]:
    try:
        rgb_frame = frame.reformat(format="rgb24")
        width = int(rgb_frame.width)
        height = int(rgb_frame.height)
        plane = rgb_frame.planes[0]
        stride = int(plane.line_size)
        payload = bytes(plane)
    except Exception as error:
        raise _media_error(
            "media_image_conversion_failed",
            "Decoded video frame could not be converted to RGB",
        ) from error
    if width <= 0 or height <= 0 or stride < width * 3:
        raise _media_error(
            "media_image_conversion_failed",
            "Decoded video frame has invalid RGB dimensions",
        )
    row_size = width * 3
    if len(payload) < stride * height:
        raise _media_error(
            "media_image_conversion_failed",
            "Decoded video frame RGB payload is incomplete",
        )
    return b"".join(
        payload[row * stride : row * stride + row_size]
        for row in range(height)
    ), width, height


def _transform_rgb(
    payload: bytes,
    width: int,
    height: int,
    transform: VideoDisplayTransform,
    cancel_event: Event,
) -> tuple[bytes, int, int]:
    if transform.mirrored_horizontally:
        mirrored = bytearray(len(payload))
        for y in range(height):
            _check_cancelled(cancel_event)
            for x in range(width):
                source = (y * width + x) * 3
                target = (y * width + width - 1 - x) * 3
                mirrored[target : target + 3] = payload[source : source + 3]
        payload = bytes(mirrored)
    rotation = transform.rotation_degrees_cw
    if rotation == 0:
        return payload, width, height
    if rotation in (90, 270):
        output_width, output_height = height, width
    else:
        output_width, output_height = width, height
    output = bytearray(output_width * output_height * 3)
    for y in range(height):
        _check_cancelled(cancel_event)
        for x in range(width):
            if rotation == 90:
                output_x, output_y = height - 1 - y, x
            elif rotation == 180:
                output_x, output_y = width - 1 - x, height - 1 - y
            else:
                output_x, output_y = y, width - 1 - x
            source = (y * width + x) * 3
            target = (output_y * output_width + output_x) * 3
            output[target : target + 3] = payload[source : source + 3]
    return bytes(output), output_width, output_height


def effective_display_aspect(
    width: int,
    height: int,
    pixel_aspect_ratio: Fraction,
    transform: VideoDisplayTransform,
) -> Fraction:
    """Return the display aspect ratio after rotation and pixel aspect."""

    effective_pixel_aspect = (
        pixel_aspect_ratio
        if transform.rotation_degrees_cw in (0, 180)
        else Fraction(1, 1) / pixel_aspect_ratio
    )
    return Fraction(width, height) * effective_pixel_aspect


def resize_rgb_to_fit(
    payload: bytes,
    width: int,
    height: int,
    pixel_aspect_ratio: Fraction,
    transform: VideoDisplayTransform,
    max_width: int,
    max_height: int,
    cancel_event: Event,
) -> tuple[bytes, int, int]:
    """Downscale inside a bounding box, preserving display aspect."""

    display_aspect = effective_display_aspect(
        width,
        height,
        pixel_aspect_ratio,
        transform,
    )
    if Fraction(max_width, max_height) <= display_aspect:
        output_width = max_width
        output_height = max(
            1,
            _round_fraction(Fraction(max_width, 1) / display_aspect),
        )
    else:
        output_height = max_height
        output_width = max(
            1,
            _round_fraction(Fraction(max_height, 1) * display_aspect),
        )
    if (
        output_width == width
        and output_height == height
        and Fraction(width, height) == display_aspect
    ):
        return payload, width, height
    return _sample_rgb(
        payload,
        width,
        height,
        output_width,
        output_height,
        cancel_event,
    )


def resize_rgb_to_cover(
    payload: bytes,
    width: int,
    height: int,
    pixel_aspect_ratio: Fraction,
    transform: VideoDisplayTransform,
    target_width: int,
    target_height: int,
    cancel_event: Event,
) -> tuple[bytes, int, int]:
    """Center-crop to the target aspect then scale to fill the exact cell.

    The crop is driven by the *target cell* aspect, not by the source display
    aspect, so a source that is wider or taller than the cell loses the
    overflowing edges instead of being stretched to the target shape.
    """

    if target_width <= 0 or target_height <= 0:
        raise ValueError("target dimensions must be positive")
    effective_pixel_aspect = (
        pixel_aspect_ratio
        if transform.rotation_degrees_cw in (0, 180)
        else Fraction(1, 1) / pixel_aspect_ratio
    )
    display_width = Fraction(width, 1) * effective_pixel_aspect
    display_height = Fraction(height, 1)
    display_aspect = display_width / display_height
    target_aspect = Fraction(target_width, target_height)
    if display_aspect > target_aspect:
        # Display is wider than the cell: keep a centered narrower slice.
        keep_display_width = display_height * target_aspect
        crop_width = min(
            width,
            max(1, _round_fraction(keep_display_width / effective_pixel_aspect)),
        )
        if crop_width < width:
            offset_x = max(0, (width - crop_width) // 2)
            payload = _crop_rgb_columns(
                payload, width, height, offset_x, crop_width
            )
            width = crop_width
    elif display_aspect < target_aspect:
        # Display is taller than the cell: keep a centered shorter slice.
        keep_display_height = display_width / target_aspect
        crop_height = min(
            height,
            max(1, _round_fraction(keep_display_height)),
        )
        if crop_height < height:
            offset_y = max(0, (height - crop_height) // 2)
            payload = _crop_rgb_rows(
                payload, width, height, offset_y, crop_height
            )
            height = crop_height
    if width == target_width and height == target_height:
        return payload, width, height
    return _sample_rgb(
        payload,
        width,
        height,
        target_width,
        target_height,
        cancel_event,
    )


def _crop_rgb_columns(
    payload: bytes,
    width: int,
    height: int,
    offset_x: int,
    crop_width: int,
) -> bytes:
    row_size = crop_width * 3
    return b"".join(
        payload[
            row * width * 3 + offset_x * 3 : row * width * 3 + offset_x * 3
            + row_size
        ]
        for row in range(height)
    )


def _crop_rgb_rows(
    payload: bytes,
    width: int,
    height: int,
    offset_y: int,
    crop_height: int,
) -> bytes:
    start = offset_y * width * 3
    end = min(len(payload), start + crop_height * width * 3)
    return payload[start:end]


def _sample_rgb(
    payload: bytes,
    width: int,
    height: int,
    output_width: int,
    output_height: int,
    cancel_event: Event,
) -> tuple[bytes, int, int]:
    if output_width <= 0 or output_height <= 0:
        raise ValueError("output dimensions must be positive")
    resized = bytearray(output_width * output_height * 3)
    for output_y in range(output_height):
        _check_cancelled(cancel_event)
        source_y = min(
            height - 1,
            ((output_y * 2 + 1) * height) // (output_height * 2),
        )
        for output_x in range(output_width):
            source_x = min(
                width - 1,
                ((output_x * 2 + 1) * width) // (output_width * 2),
            )
            source = (source_y * width + source_x) * 3
            target = (output_y * output_width + output_x) * 3
            resized[target : target + 3] = payload[source : source + 3]
    return bytes(resized), output_width, output_height


def _path_from_target(target: LocalSemanticMediaTarget) -> Path:
    host_flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    if target.path_flavor is not host_flavor:
        raise _media_error(
            "media_target_not_addressable",
            "Media sample target is not addressable on this host",
        )
    return Path(target.normalized_absolute_path)


def _open_input(av: ModuleType, path: Path) -> Any:
    try:
        return av.open(str(path), mode="r")
    except PermissionError as error:
        raise _media_error(
            "media_access_denied",
            "Media sample file is inaccessible",
        ) from error
    except (OSError, av.error.FFmpegError) as error:
        raise _media_error(
            "media_open_failed",
            "Media sample file could not be opened",
        ) from error
    except Exception as error:
        raise _media_error(
            "media_open_failed",
            "Media sample file could not be opened",
        ) from error


def _signature_for_binding(
    baseline: ExpectedMediaBaseline,
    binding: ContainerStreamBinding,
) -> Any | None:
    for signature in baseline.physical_streams:
        if signature.container_stream_index != binding.container_stream_index:
            continue
        if signature.kind is not binding.kind:
            return None
        if (
            binding.format_stream_id is not None
            and signature.format_stream_id != binding.format_stream_id
        ):
            return None
        return signature
    return None


def _ensure_revision(
    baseline: ExpectedMediaBaseline,
    stat_result: os.stat_result,
) -> None:
    identity = _file_identity(stat_result)
    if (
        stat_result.st_size != baseline.size_bytes
        or stat_result.st_mtime_ns != baseline.modified_time_ns
        or (
            baseline.file_identity is not None
            and identity != baseline.file_identity
        )
    ):
        raise _media_error(
            "media_revision_changed",
            "Media revision differs from the accepted observation",
        )


def _ensure_decode_file(
    decode_file: SampleDecodeFile,
    stat_result: os.stat_result,
) -> None:
    """Validate the derived payload a sample is about to decode from.

    The same stat identity that made the binding valid must still hold: a
    truncated, replaced or deleted proxy is a typed media failure, never a
    silently decoded frame of another file.
    """

    if (
        stat_result.st_size != decode_file.byte_size
        or stat_result.st_mtime_ns != decode_file.modified_time_ns
        or (
            decode_file.file_identity is not None
            and _file_identity(stat_result) != decode_file.file_identity
        )
    ):
        raise _media_error(
            "media_revision_changed",
            "Derived decode file differs from the verified binding",
        )


def _select_decode_file_video_stream(
    container: Any,
    source: VideoSampleSource,
) -> Any:
    """Select the single video stream of a verified derived file.

    A proxy is its own container, so the saved global stream index of the
    original media does not address it; the stream facts were proven
    equivalent by the owner that published it, and the selected stream is
    validated against those facts immediately afterwards.
    """

    stream = next(
        (
            candidate
            for candidate in container.streams
            if getattr(candidate, "type", None) == StreamKind.VIDEO.value
        ),
        None,
    )
    if stream is None:
        raise _media_error(
            "media_binding_mismatch",
            "Derived decode file has no video stream",
            container_stream_index=source.binding.container_stream_index,
        )
    return stream


def _validate_decode_file_stream(
    header: Any,
    decode_file: SampleDecodeFile,
    binding: ContainerStreamBinding,
) -> None:
    """Validate one derived file against its verified stream facts.

    A proxy may legitimately differ in codec, bitrate, GOP structure, time base
    and stream id, so exactly the consumable facts are checked: the coded
    raster, the pixel aspect ratio and the presentation mapping. Frame count
    and tail duration are covered by the owner's fact equivalence, and the
    presentation start below is the rebased proxy origin.
    """

    if header.stream_type != StreamKind.VIDEO.value:
        raise _media_error(
            "media_binding_kind_mismatch",
            "Derived decode stream is not video",
            container_stream_index=binding.container_stream_index,
        )
    for field_name in (
        "coded_width_pixels",
        "coded_height_pixels",
        "pixel_aspect_ratio",
    ):
        if getattr(header, field_name) != getattr(decode_file, field_name):
            raise _media_error(
                "media_stream_fact_changed",
                "Derived decode stream facts differ from the verified binding",
                container_stream_index=binding.container_stream_index,
            )
    if header.start_time is not None and header.time_base is not None:
        header_start = Time.seconds(
            Fraction(header.start_time) * header.time_base
        )
        if header_start != decode_file.first_presentation_time:
            raise _media_error(
                "media_stream_fact_changed",
                "Derived decode stream start differs from the verified "
                "binding",
                container_stream_index=binding.container_stream_index,
            )


def _file_identity(stat_result: os.stat_result) -> str | None:
    device = getattr(stat_result, "st_dev", None)
    inode = getattr(stat_result, "st_ino", None)
    if (
        isinstance(device, bool)
        or not isinstance(device, int)
        or isinstance(inode, bool)
        or not isinstance(inode, int)
    ):
        return None
    return f"{device}:{inode}"


def _check_cancelled(cancel_event: Event) -> None:
    if cancel_event.is_set():
        raise SampleDecodeCancelled()


def _floor_fraction(value: Fraction) -> int:
    return value.numerator // value.denominator


def _round_fraction(value: Fraction) -> int:
    return (value.numerator * 2 + value.denominator) // (2 * value.denominator)


__all__: list[str] = []
