from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from math import lcm
from pathlib import Path
from typing import Any

from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange

from ._pyav import _load_pyav
from .audio_time import (
    AudioOutputSpec,
    AudioSampleFormat,
    AudioSampleWindow,
    audio_sample_index_at_or_after,
    resolve_audio_sample_window,
)
from .errors import MediaError, _media_error


@dataclass(frozen=True, slots=True)
class PyAVAudioDecodeRequest:
    """Pure request for one exact Timeline audio content segment."""

    media_path: Path
    timeline_range: TimeRange
    source_range: TimeRange
    presentation_offset: Time
    linked_video_presentation_offset: Time
    declared_sample_rate: int | None
    binding: ContainerStreamBinding | None
    linked_video_binding: ContainerStreamBinding | None
    output_spec: AudioOutputSpec
    block_target: Time = Time(1, 50)

    def __post_init__(self) -> None:
        try:
            path = Path(self.media_path)
        except TypeError as error:
            raise TypeError("media_path must be path-like") from error
        object.__setattr__(self, "media_path", path)
        if not isinstance(self.timeline_range, TimeRange):
            raise TypeError("timeline_range must be a TimeRange")
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if self.timeline_range.duration != self.source_range.duration:
            raise _media_error(
                "media_audio_sample_mapping_invalid",
                "Timeline/source decode ranges must have equal durations",
            )
        for field, value in (
            ("presentation_offset", self.presentation_offset),
            (
                "linked_video_presentation_offset",
                self.linked_video_presentation_offset,
            ),
        ):
            if not isinstance(value, Time):
                raise TypeError(f"{field} must be a Time")
        if self.declared_sample_rate is not None and (
            isinstance(self.declared_sample_rate, bool)
            or not isinstance(self.declared_sample_rate, int)
            or self.declared_sample_rate <= 0
        ):
            raise _media_error(
                "media_audio_timing_unavailable",
                "declared_sample_rate must be positive or None",
            )
        if not isinstance(self.output_spec, AudioOutputSpec):
            raise TypeError("output_spec must be an AudioOutputSpec")
        if not isinstance(self.block_target, Time) or self.block_target <= Time.zero():
            raise ValueError("block_target must be a positive Time")


@dataclass(frozen=True, slots=True)
class DecodedPCMBlock:
    output_start_frame: int
    output_end_frame: int
    payload: bytes

    def __post_init__(self) -> None:
        if (
            isinstance(self.output_start_frame, bool)
            or not isinstance(self.output_start_frame, int)
            or self.output_start_frame < 0
        ):
            raise ValueError("output_start_frame must be non-negative")
        if (
            isinstance(self.output_end_frame, bool)
            or not isinstance(self.output_end_frame, int)
            or self.output_end_frame <= self.output_start_frame
        ):
            raise ValueError("output_end_frame must exceed output_start_frame")
        if not isinstance(self.payload, bytes):
            raise TypeError("payload must be bytes")

    @property
    def output_frame_count(self) -> int:
        return self.output_end_frame - self.output_start_frame


@dataclass(frozen=True, slots=True)
class DecodedAudioSegment:
    window: AudioSampleWindow
    physical_first_presentation_time: Time
    linked_video_first_presentation_time: Time
    phase_time_base: Fraction
    first_rebased_input_time: Time | None
    blocks: tuple[DecodedPCMBlock, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.window, AudioSampleWindow):
            raise TypeError("window must be an AudioSampleWindow")
        if not isinstance(self.physical_first_presentation_time, Time):
            raise TypeError("physical_first_presentation_time must be a Time")
        if not isinstance(self.linked_video_first_presentation_time, Time):
            raise TypeError("linked_video_first_presentation_time must be a Time")
        if not isinstance(self.phase_time_base, Fraction) or self.phase_time_base <= 0:
            raise TypeError("phase_time_base must be a positive Fraction")
        if self.first_rebased_input_time is not None and not isinstance(
            self.first_rebased_input_time,
            Time,
        ):
            raise TypeError("first_rebased_input_time must be Time or None")
        blocks = tuple(self.blocks)
        if any(not isinstance(block, DecodedPCMBlock) for block in blocks):
            raise TypeError("blocks must contain DecodedPCMBlock values")
        expected = self.window.output_start_frame
        for block in blocks:
            if block.output_start_frame != expected:
                raise ValueError("Decoded PCM blocks must be contiguous")
            expected = block.output_end_frame
        if expected != self.window.output_end_frame:
            raise ValueError("Decoded PCM blocks must cover the canonical output window")
        object.__setattr__(self, "blocks", blocks)


@dataclass(frozen=True, slots=True)
class _ExactAudioDecodeResult:
    window: AudioSampleWindow
    phase_time_base: Fraction
    first_rebased_input_time: Time | None
    blocks: tuple[DecodedPCMBlock, ...]


class AudioDecodeCancelled(Exception):
    """Cooperative cancellation marker; never exposed as a media failure."""


def decode_audio_with_pyav(
    request: PyAVAudioDecodeRequest,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> DecodedAudioSegment:
    """Decode/resample one content segment on the absolute Timeline grid."""
    if not isinstance(request, PyAVAudioDecodeRequest):
        raise TypeError("request must be a PyAVAudioDecodeRequest")
    is_cancelled = cancelled or _never_cancelled
    _check_cancelled(is_cancelled)
    _validate_path(request.media_path)
    audio_binding = _require_binding(request.binding, kind=StreamKind.AUDIO)
    video_binding = _require_binding(
        request.linked_video_binding,
        kind=StreamKind.VIDEO,
    )
    av = _load_pyav()
    container = _open_input(av, request.media_path)
    try:
        audio_stream = select_bound_pyav_stream(container, audio_binding)
        video_stream = select_bound_pyav_stream(container, video_binding)
        source_rate = _audio_sample_rate(audio_stream)
        if request.declared_sample_rate is None:
            raise _media_error(
                "media_audio_timing_unavailable",
                "Core audio stream has no declared sample rate",
                container_stream_index=audio_binding.container_stream_index,
            )
        if source_rate != request.declared_sample_rate:
            raise _media_error(
                "media_audio_sample_rate_mismatch",
                "Physical and declared audio sample rates differ",
                container_stream_index=audio_binding.container_stream_index,
                details={
                    "actual_sample_rate": source_rate,
                    "declared_sample_rate": request.declared_sample_rate,
                },
            )
        audio_first = _first_presentation_time(
            av,
            request.media_path,
            audio_stream,
            audio_binding,
        )
        video_first = _first_presentation_time(
            av,
            request.media_path,
            video_stream,
            video_binding,
        )
        _validate_saved_presentation_offset(request, audio_first, video_first)
        decoded = _decode_exact_audio_stream_with_pyav(
            av=av,
            container=container,
            audio_stream=audio_stream,
            audio_binding=audio_binding,
            physical_first_presentation_time=audio_first,
            source_sample_rate=source_rate,
            timeline_range=request.timeline_range,
            source_range=request.source_range,
            output_spec=request.output_spec,
            block_target=request.block_target,
            cancelled=is_cancelled,
        )
        return DecodedAudioSegment(
            window=decoded.window,
            physical_first_presentation_time=audio_first,
            linked_video_first_presentation_time=video_first,
            phase_time_base=decoded.phase_time_base,
            first_rebased_input_time=decoded.first_rebased_input_time,
            blocks=decoded.blocks,
        )
    except AudioDecodeCancelled:
        raise
    except MediaError:
        raise
    except (OSError, av.error.FFmpegError) as error:
        raise _media_error(
            "media_decode_failed",
            f"Unable to decode audio from {request.media_path}: {error}",
            container_stream_index=audio_binding.container_stream_index,
        ) from error
    except Exception as error:
        raise _media_error(
            "media_decode_failed",
            f"Unexpected audio decode failure in {request.media_path}: {error}",
            container_stream_index=audio_binding.container_stream_index,
        ) from error
    finally:
        container.close()


def _decode_exact_audio_stream_with_pyav(
    *,
    av: Any,
    container: Any,
    audio_stream: Any,
    audio_binding: ContainerStreamBinding,
    physical_first_presentation_time: Time,
    source_sample_rate: int,
    timeline_range: TimeRange,
    source_range: TimeRange,
    output_spec: AudioOutputSpec,
    block_target: Time,
    cancelled: Callable[[], bool],
) -> _ExactAudioDecodeResult:
    """Execute one preselected exact Audio Stream."""
    window = resolve_audio_sample_window(
        timeline_range=timeline_range,
        source_range=source_range,
        source_sample_rate=source_sample_rate,
        output_spec=output_spec,
    )
    phase_time_base = _phase_time_base(
        timeline_range=timeline_range,
        source_range=source_range,
        physical_first_presentation_time=physical_first_presentation_time,
        source_sample_rate=source_sample_rate,
        output_spec=output_spec,
        stream_time_base=_stream_time_base(audio_stream, audio_binding),
    )
    if window.output_frame_count == 0:
        return _ExactAudioDecodeResult(
            window=window,
            phase_time_base=phase_time_base,
            first_rebased_input_time=None,
            blocks=(),
        )

    _seek_audio(
        container,
        audio_stream,
        physical_first_presentation_time + source_range.start,
    )
    payload, first_rebased = _decode_resampled_payload(
        av=av,
        container=container,
        stream=audio_stream,
        timeline_range=timeline_range,
        source_range=source_range,
        output_spec=output_spec,
        window=window,
        physical_first_presentation_time=physical_first_presentation_time,
        phase_time_base=phase_time_base,
        source_sample_rate=source_sample_rate,
        cancelled=cancelled,
    )
    blocks = _split_payload(
        payload,
        window=window,
        output_spec=output_spec,
        block_target=block_target,
    )
    return _ExactAudioDecodeResult(
        window=window,
        phase_time_base=phase_time_base,
        first_rebased_input_time=first_rebased,
        blocks=blocks,
    )


def _decode_resampled_payload(
    *,
    av: Any,
    container: Any,
    stream: Any,
    timeline_range: TimeRange,
    source_range: TimeRange,
    output_spec: AudioOutputSpec,
    window: AudioSampleWindow,
    physical_first_presentation_time: Time,
    phase_time_base: Fraction,
    source_sample_rate: int,
    cancelled: Callable[[], bool],
) -> tuple[bytes, Time]:
    output_format = _pyav_output_format(output_spec.sample_format)
    output_layout = "mono" if output_spec.channel_count == 1 else "stereo"
    try:
        resampler = av.AudioResampler(
            format=output_format,
            layout=output_layout,
            rate=output_spec.sample_rate,
        )
    except Exception as error:
        raise _media_error(
            "media_resample_failed",
            f"Unable to create audio resampler: {error}",
        ) from error

    physical_start = physical_first_presentation_time + source_range.start
    physical_end = physical_first_presentation_time + source_range.end
    preroll = Time(1, 10)
    decode_start = max(physical_first_presentation_time, physical_start - preroll)
    decode_end = physical_end + preroll
    output_parts: list[tuple[int, bytes]] = []
    previous_start: Fraction | None = None
    previous_end: Fraction | None = None
    first_rebased: Time | None = None
    fed_frames = 0
    reached_end = False

    try:
        for packet in container.demux(stream):
            _check_cancelled(cancelled)
            for frame in packet.decode():
                _check_cancelled(cancelled)
                physical_time = _frame_time(frame)
                frame_rate = getattr(frame, "sample_rate", None)
                samples = getattr(frame, "samples", None)
                if (
                    isinstance(frame_rate, bool)
                    or not isinstance(frame_rate, int)
                    or frame_rate != source_sample_rate
                    or isinstance(samples, bool)
                    or not isinstance(samples, int)
                    or samples <= 0
                ):
                    raise _media_error(
                        "media_audio_sample_rate_mismatch",
                        "Decoded audio frame rate/sample count is invalid",
                        details={
                            "frame_sample_rate": frame_rate,
                            "stream_sample_rate": source_sample_rate,
                            "samples": samples,
                        },
                    )
                channel_count = len(getattr(frame.layout, "channels", ()))
                if channel_count not in (1, 2):
                    raise _media_error(
                        "media_audio_layout_unsupported",
                        "v0.10 supports only mono/stereo source layouts",
                        details={"channel_count": channel_count},
                    )
                physical_fraction = physical_time.to_fraction()
                frame_end = physical_fraction + Fraction(samples, source_sample_rate)
                if previous_start is not None and physical_fraction <= previous_start:
                    raise _media_error(
                        "media_audio_pts_discontinuity",
                        "Decoded audio PTS is not strictly increasing",
                    )
                if previous_end is not None and physical_fraction != previous_end:
                    raise _media_error(
                        "media_audio_pts_discontinuity",
                        "Decoded audio PTS is not sample-contiguous",
                        details={
                            "actual": physical_fraction,
                            "expected": previous_end,
                        },
                    )
                previous_start = physical_fraction
                previous_end = frame_end
                if frame_end <= decode_start.to_fraction():
                    continue
                if physical_fraction >= decode_end.to_fraction():
                    reached_end = True
                    break

                rebased = timeline_range.start + (
                    (physical_time - physical_first_presentation_time)
                    - source_range.start
                )
                rebased_pts = rebased.to_fraction() / phase_time_base
                if rebased_pts.denominator != 1:
                    raise _media_error(
                        "media_resample_phase_unrepresentable",
                        "Timeline-rebased input PTS is not exact in the selected time base",
                        details={
                            "rebased_time": rebased,
                            "phase_time_base": phase_time_base,
                        },
                    )
                frame.time_base = phase_time_base
                frame.pts = rebased_pts.numerator
                if first_rebased is None:
                    first_rebased = rebased
                fed_frames += 1
                try:
                    outputs = resampler.resample(frame)
                except Exception as error:
                    raise _media_error(
                        "media_resample_failed",
                        f"AudioResampler rejected Timeline-rebased input: {error}",
                    ) from error
                _collect_output_frames(
                    outputs,
                    output_parts,
                    output_spec=output_spec,
                )
            if reached_end:
                break
        _check_cancelled(cancelled)
        if fed_frames == 0 or first_rebased is None:
            raise _media_error(
                "media_audio_sample_unavailable",
                "No decoded audio samples cover the requested source range",
            )
        try:
            flushed = resampler.resample(None)
        except Exception as error:
            raise _media_error(
                "media_resample_failed",
                f"Unable to flush AudioResampler: {error}",
            ) from error
        _collect_output_frames(
            flushed,
            output_parts,
            output_spec=output_spec,
        )
    except MediaError:
        raise
    except AudioDecodeCancelled:
        raise
    except (OSError, av.error.FFmpegError) as error:
        raise _media_error(
            "media_decode_failed",
            f"Unable to demux/decode audio: {error}",
        ) from error

    payload = _crop_contiguous_output(
        output_parts,
        output_start=window.output_start_frame,
        output_end=window.output_end_frame,
        bytes_per_frame=_bytes_per_output_frame(output_spec),
    )
    return payload, first_rebased


def _collect_output_frames(
    frames: list[Any],
    parts: list[tuple[int, bytes]],
    *,
    output_spec: AudioOutputSpec,
) -> None:
    bytes_per_frame = _bytes_per_output_frame(output_spec)
    for frame in frames:
        pts = getattr(frame, "pts", None)
        time_base = getattr(frame, "time_base", None)
        samples = getattr(frame, "samples", None)
        if (
            isinstance(pts, bool)
            or not isinstance(pts, int)
            or time_base is None
            or isinstance(samples, bool)
            or not isinstance(samples, int)
            or samples <= 0
        ):
            raise _media_error(
                "media_resample_failed",
                "Resampled audio frame has invalid timing",
            )
        start = Fraction(pts) * Fraction(time_base) * output_spec.sample_rate
        if start.denominator != 1:
            raise _media_error(
                "media_resample_failed",
                "Resampled audio PTS is not on the output sample grid",
                details={"output_position": start},
            )
        raw = bytes(frame.planes[0])
        expected_bytes = samples * bytes_per_frame
        if len(raw) < expected_bytes:
            raise _media_error(
                "media_resample_output_short",
                "Resampled audio plane is shorter than its sample count",
            )
        parts.append((start.numerator, raw[:expected_bytes]))


def _crop_contiguous_output(
    parts: list[tuple[int, bytes]],
    *,
    output_start: int,
    output_end: int,
    bytes_per_frame: int,
) -> bytes:
    cursor = output_start
    payload = bytearray()
    for part_start, raw in parts:
        part_frames = len(raw) // bytes_per_frame
        part_end = part_start + part_frames
        if part_end <= cursor or part_start >= output_end:
            continue
        take_start = max(cursor, part_start)
        if take_start > cursor:
            raise _media_error(
                "media_resample_output_short",
                "Resampled output has a gap before the canonical Timeline window",
                details={"expected_output_frame": cursor, "actual": take_start},
            )
        take_end = min(part_end, output_end)
        byte_start = (take_start - part_start) * bytes_per_frame
        byte_end = (take_end - part_start) * bytes_per_frame
        payload.extend(raw[byte_start:byte_end])
        cursor = take_end
        if cursor == output_end:
            break
    if cursor != output_end:
        raise _media_error(
            "media_resample_output_short",
            "Resampled output does not cover the canonical Timeline window",
            details={"actual_end": cursor, "expected_end": output_end},
        )
    return bytes(payload)


def _split_payload(
    payload: bytes,
    *,
    window: AudioSampleWindow,
    output_spec: AudioOutputSpec,
    block_target: Time,
) -> tuple[DecodedPCMBlock, ...]:
    bytes_per_frame = _bytes_per_output_frame(output_spec)
    expected_bytes = window.output_frame_count * bytes_per_frame
    if len(payload) != expected_bytes:
        raise _media_error(
            "media_resample_output_short",
            "PCM payload length does not match the canonical output window",
        )
    block_frames = max(
        1,
        audio_sample_index_at_or_after(block_target, output_spec.sample_rate),
    )
    blocks = []
    start = window.output_start_frame
    while start < window.output_end_frame:
        end = min(start + block_frames, window.output_end_frame)
        byte_start = (start - window.output_start_frame) * bytes_per_frame
        byte_end = (end - window.output_start_frame) * bytes_per_frame
        blocks.append(DecodedPCMBlock(start, end, payload[byte_start:byte_end]))
        start = end
    return tuple(blocks)


def _phase_time_base(
    *,
    timeline_range: TimeRange,
    source_range: TimeRange,
    physical_first_presentation_time: Time,
    source_sample_rate: int,
    output_spec: AudioOutputSpec,
    stream_time_base: Fraction,
) -> Fraction:
    denominators = (
        timeline_range.start.to_fraction().denominator,
        source_range.start.to_fraction().denominator,
        physical_first_presentation_time.to_fraction().denominator,
        stream_time_base.denominator,
        source_sample_rate,
        output_spec.sample_rate,
    )
    denominator = lcm(*denominators)
    if denominator > 2_147_483_647:
        raise _media_error(
            "media_resample_phase_unrepresentable",
            "Exact Timeline phase exceeds FFmpeg rational time-base limits",
            details={"required_denominator": denominator},
        )
    return Fraction(1, denominator)


def _validate_saved_presentation_offset(
    request: PyAVAudioDecodeRequest,
    audio_first: Time,
    video_first: Time,
) -> None:
    actual = audio_first - video_first
    saved = request.presentation_offset - request.linked_video_presentation_offset
    if actual != saved:
        raise _media_error(
            "media_presentation_offset_mismatch",
            "Physical A/V first-PTS difference does not match the saved offsets",
            details={"actual": actual, "saved": saved},
        )


def _require_binding(
    binding: ContainerStreamBinding | None,
    *,
    kind: StreamKind,
) -> ContainerStreamBinding:
    if binding is None:
        raise _media_error(
            "media_binding_missing",
            f"Core {kind.value} stream has no physical container binding",
        )
    if not isinstance(binding, ContainerStreamBinding) or binding.kind is not kind:
        raise _media_error(
            "media_binding_kind_mismatch",
            f"Saved binding is not a {kind.value} binding",
        )
    return binding


def select_bound_pyav_stream(container: Any, binding: ContainerStreamBinding) -> Any:
    """Strictly select one PyAV-like stream by the saved global binding."""
    if not isinstance(binding, ContainerStreamBinding):
        raise TypeError("binding must be a ContainerStreamBinding")
    stream = next(
        (
            candidate
            for candidate in container.streams
            if getattr(candidate, "index", None) == binding.container_stream_index
        ),
        None,
    )
    if stream is None:
        raise _media_error(
            "media_binding_index_missing",
            "Bound global container stream index is absent",
            container_stream_index=binding.container_stream_index,
        )
    if getattr(stream, "type", None) != binding.kind.value:
        raise _media_error(
            "media_binding_kind_mismatch",
            "Physical stream kind does not match the saved binding",
            container_stream_index=binding.container_stream_index,
        )
    if (
        binding.format_stream_id is not None
        and getattr(stream, "id", None) != binding.format_stream_id
    ):
        raise _media_error(
            "media_binding_id_mismatch",
            "Physical format-specific stream ID does not match the saved binding",
            container_stream_index=binding.container_stream_index,
        )
    return stream


def _first_presentation_time(
    av: Any,
    path: Path,
    stream: Any,
    binding: ContainerStreamBinding,
) -> Time:
    time_base = _stream_time_base(stream, binding)
    start_time = getattr(stream, "start_time", None)
    if isinstance(start_time, int) and not isinstance(start_time, bool):
        return Time.seconds(Fraction(start_time) * time_base)

    probe_container = _open_input(av, path)
    try:
        probe_stream = select_bound_pyav_stream(probe_container, binding)
        for frame in probe_container.decode(probe_stream):
            return _frame_time(frame)
    except (OSError, av.error.FFmpegError) as error:
        raise _media_error(
            "media_audio_timing_unavailable",
            f"Unable to decode first presentation PTS: {error}",
            container_stream_index=binding.container_stream_index,
        ) from error
    finally:
        probe_container.close()
    raise _media_error(
        "media_audio_timing_unavailable",
        "Bound stream has no first presentation PTS",
        container_stream_index=binding.container_stream_index,
    )


def _stream_time_base(stream: Any, binding: ContainerStreamBinding) -> Fraction:
    value = getattr(stream, "time_base", None)
    try:
        result = Fraction(value)
    except (TypeError, ValueError, ZeroDivisionError) as error:
        raise _media_error(
            "media_audio_timing_unavailable",
            "Bound stream has no usable time base",
            container_stream_index=binding.container_stream_index,
        ) from error
    if result <= 0:
        raise _media_error(
            "media_audio_timing_unavailable",
            "Bound stream time base must be positive",
            container_stream_index=binding.container_stream_index,
        )
    return result


def _frame_time(frame: Any) -> Time:
    pts = getattr(frame, "pts", None)
    time_base = getattr(frame, "time_base", None)
    if isinstance(pts, bool) or not isinstance(pts, int) or time_base is None:
        raise _media_error(
            "media_audio_pts_discontinuity",
            "Decoded audio frame has no usable PTS/time base",
        )
    try:
        return Time.seconds(Fraction(pts) * Fraction(time_base))
    except (TypeError, ValueError, ZeroDivisionError) as error:
        raise _media_error(
            "media_audio_pts_discontinuity",
            "Decoded audio frame has an invalid PTS/time base",
        ) from error


def _audio_sample_rate(stream: Any) -> int:
    codec_context = getattr(stream, "codec_context", None)
    value = getattr(codec_context, "sample_rate", None)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _media_error(
            "media_audio_timing_unavailable",
            "Physical audio stream has no sample rate",
            container_stream_index=getattr(stream, "index", None),
        )
    return value


def _seek_audio(container: Any, stream: Any, physical_time: Time) -> None:
    time_base = Fraction(stream.time_base)
    timestamp = _floor_fraction(physical_time.to_fraction() / time_base)
    try:
        container.seek(timestamp, backward=True, any_frame=False, stream=stream)
    except Exception as error:
        raise _media_error(
            "media_seek_failed",
            f"Unable to seek audio stream: {error}",
            container_stream_index=getattr(stream, "index", None),
        ) from error


def _open_input(av: Any, path: Path) -> Any:
    try:
        return av.open(str(path), mode="r")
    except PermissionError as error:
        raise _media_error(
            "media_access_denied",
            f"Permission denied while opening media: {path}",
        ) from error
    except (OSError, av.error.FFmpegError) as error:
        raise _media_error(
            "media_open_failed",
            f"Unable to open media file {path}: {error}",
        ) from error


def _validate_path(path: Path) -> None:
    if not path.exists():
        raise _media_error(
            "media_file_missing",
            f"Media file does not exist: {path}",
        )
    if not path.is_file():
        raise _media_error(
            "media_not_file",
            f"Media path is not a file: {path}",
        )


def _pyav_output_format(sample_format: AudioSampleFormat) -> str:
    return {
        AudioSampleFormat.UINT8: "u8",
        AudioSampleFormat.INT16: "s16",
        AudioSampleFormat.INT32: "s32",
        AudioSampleFormat.FLOAT32: "flt",
    }[sample_format]


def _bytes_per_output_frame(output_spec: AudioOutputSpec) -> int:
    bytes_per_sample = {
        AudioSampleFormat.UINT8: 1,
        AudioSampleFormat.INT16: 2,
        AudioSampleFormat.INT32: 4,
        AudioSampleFormat.FLOAT32: 4,
    }[output_spec.sample_format]
    return bytes_per_sample * output_spec.channel_count


def _floor_fraction(value: Fraction) -> int:
    return value.numerator // value.denominator


def _check_cancelled(cancelled: Callable[[], bool]) -> None:
    if cancelled():
        raise AudioDecodeCancelled()


def _never_cancelled() -> bool:
    return False


__all__ = [
    "AudioDecodeCancelled",
    "DecodedAudioSegment",
    "DecodedPCMBlock",
    "PyAVAudioDecodeRequest",
    "decode_audio_with_pyav",
    "select_bound_pyav_stream",
]
