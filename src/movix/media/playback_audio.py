"""Exact Audio Stream decode/resample boundary for Program Preview and Export.

The decoder itself is now the shared Rust DSP owner
(``movix._native.NativeAudioMixer.decode_segment``); this module keeps the pure
public request/result DTOs, the strict physical binding selection used by the
remaining PyAV video path, and the thin adapter that maps a resolved request to
the native decoder.  It owns no decode, resample or mix algorithm.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange

from ._native import load_native_module
from .audio_time import (
    AudioOutputSpec,
    AudioSampleFormat,
    AudioSampleWindow,
    resolve_audio_sample_window,
)
from .errors import MediaError, _media_error


SUPPORTED_AUDIO_CHANNEL_COUNTS = frozenset({1, 2})
"""Physical audio layouts the exact-Stream decoder can execute (mono/stereo)."""


@dataclass(frozen=True, slots=True)
class PyAVAudioDecodeRequest:
    """Pure request for one exact Timeline audio content segment."""

    media_path: Path
    timeline_range: TimeRange
    source_range: TimeRange
    binding: ContainerStreamBinding
    physical_first_presentation_time: Time
    source_sample_rate: int
    output_spec: AudioOutputSpec
    block_target: Time = Time(1, 50)
    channels: tuple[int, int] | None = None
    speed: Fraction = Fraction(1)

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
        if not isinstance(self.speed, Fraction) or isinstance(self.speed, bool):
            raise TypeError("speed must be an exact Fraction")
        if self.speed <= 0:
            raise _media_error(
                "media_audio_sample_mapping_invalid",
                "Audio decode speed must be greater than zero",
            )
        if (
            self.timeline_range.duration.to_fraction() * self.speed
            != self.source_range.duration.to_fraction()
        ):
            raise _media_error(
                "media_audio_sample_mapping_invalid",
                "Timeline/source decode ranges must match the decode speed",
            )
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("binding must be a ContainerStreamBinding")
        if self.binding.kind is not StreamKind.AUDIO:
            raise _media_error(
                "media_binding_kind_mismatch",
                "Saved binding is not an audio binding",
            )
        if not isinstance(self.physical_first_presentation_time, Time):
            raise TypeError("physical_first_presentation_time must be a Time")
        if (
            isinstance(self.source_sample_rate, bool)
            or not isinstance(self.source_sample_rate, int)
            or self.source_sample_rate <= 0
        ):
            raise _media_error(
                "media_audio_timing_unavailable",
                "source_sample_rate must be a positive integer",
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
    meter_peaks: tuple[tuple[str, tuple[float, ...]], ...] = ()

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
    phase_time_base: Fraction
    first_rebased_input_time: Time | None
    blocks: tuple[DecodedPCMBlock, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.window, AudioSampleWindow):
            raise TypeError("window must be an AudioSampleWindow")
        if not isinstance(self.physical_first_presentation_time, Time):
            raise TypeError("physical_first_presentation_time must be a Time")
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


class AudioDecodeCancelled(Exception):
    """Cooperative cancellation marker; never exposed as a media failure."""


def decode_audio_with_pyav(
    request: PyAVAudioDecodeRequest,
    *,
    cancelled: Callable[[], bool] | None = None,
    mixer: object | None = None,
) -> DecodedAudioSegment:
    """Decode/resample one content segment on the absolute Timeline grid.

    The name is historical: the exact Audio Stream execution is performed by
    the shared Rust DSP owner; this function is the thin value adapter.  When
    the caller passes a long-lived ``NativeAudioMixer`` (``mixer``), the open
    container is reused across consecutive segments of the same source; a
    missing mixer creates a throwaway one, preserving the per-call open.
    """
    if not isinstance(request, PyAVAudioDecodeRequest):
        raise TypeError("request must be a PyAVAudioDecodeRequest")
    module = load_native_module()
    if mixer is None:
        mixer = module.NativeAudioMixer()
    demand = _native_decode_demand(module, request)
    try:
        result = mixer.decode_segment(
            demand,
            cancelled=cancelled,
        )
    except module.NativeDecodeCancelled:
        raise AudioDecodeCancelled() from None
    except module.NativeMediaError as error:
        code, message, index = _native_error_parts(error)
        raise _media_error(code, message, container_stream_index=index) from None
    window = resolve_audio_sample_window(
        timeline_range=request.timeline_range,
        source_range=request.source_range,
        source_sample_rate=request.source_sample_rate,
        output_spec=request.output_spec,
        speed=request.speed,
    )
    first_rebased = (
        None
        if result.first_rebased_input_time_num is None
        else Time(
            result.first_rebased_input_time_num,
            result.first_rebased_input_time_den,
        )
    )
    return DecodedAudioSegment(
        window=window,
        physical_first_presentation_time=request.physical_first_presentation_time,
        phase_time_base=Fraction(
            result.phase_time_base_num,
            result.phase_time_base_den,
        ),
        first_rebased_input_time=first_rebased,
        blocks=tuple(
            DecodedPCMBlock(
                block.output_start_frame,
                block.output_end_frame,
                block.payload,
            )
            for block in result.blocks
        ),
    )


def _native_decode_demand(module: object, request: PyAVAudioDecodeRequest) -> object:
    timeline_start = request.timeline_range.start.to_fraction()
    timeline_duration = request.timeline_range.duration.to_fraction()
    source_start = request.source_range.start.to_fraction()
    source_duration = request.source_range.duration.to_fraction()
    first_pts = request.physical_first_presentation_time.to_fraction()
    block = request.block_target.to_fraction()
    binding = request.binding
    contribution = module.NativeAudioContribution(
        channels=request.channels,
        clip_id="",
        asset_id="",
        stream_id="",
        media_path=str(request.media_path),
        source_start_num=source_start.numerator,
        source_start_den=source_start.denominator,
        source_duration_num=source_duration.numerator,
        source_duration_den=source_duration.denominator,
        physical_first_presentation_time_num=first_pts.numerator,
        physical_first_presentation_time_den=first_pts.denominator,
        source_sample_rate=request.source_sample_rate,
        binding_kind=binding.kind.value,
        container_stream_index=binding.container_stream_index,
        format_stream_id=binding.format_stream_id,
        speed=(request.speed.numerator, request.speed.denominator),
    )
    return module.NativeAudioDemand(
        generation=0,
        device_epoch=0,
        request_id=0,
        timeline_id="",
        timeline_start_num=timeline_start.numerator,
        timeline_start_den=timeline_start.denominator,
        timeline_duration_num=timeline_duration.numerator,
        timeline_duration_den=timeline_duration.denominator,
        output_sample_rate=request.output_spec.sample_rate,
        output_channel_count=request.output_spec.channel_count,
        output_sample_format=request.output_spec.sample_format.value,
        block_target_num=block.numerator,
        block_target_den=block.denominator,
        contributions=[contribution],
    )


def select_bound_pyav_stream(container: object, binding: ContainerStreamBinding) -> object:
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


def _native_error_parts(error: BaseException) -> tuple[str, str, int | None]:
    args = getattr(error, "args", ())
    code = str(args[0]) if len(args) > 0 else "media_decode_failed"
    message = str(args[1]) if len(args) > 1 else code
    index = args[2] if len(args) > 2 else None
    if isinstance(index, bool) or not isinstance(index, int):
        index = None
    return code, message, index


__all__ = [
    "AudioDecodeCancelled",
    "DecodedAudioSegment",
    "DecodedPCMBlock",
    "PyAVAudioDecodeRequest",
    "SUPPORTED_AUDIO_CHANNEL_COUNTS",
    "decode_audio_with_pyav",
    "select_bound_pyav_stream",
]
