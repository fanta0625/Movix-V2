"""Shared exact-Audio-Stream mixing for Program Preview and Export.

This module owns the single program-audio mixing algorithm. It consumes the
ordered, already-decided audio contributions produced by ``movix.program`` and
never inspects the Project, Timeline, ``AVClipLink`` or media controls. Program
keeps contribution selection, ordering and source mapping; this owner only
executes the resulting contributions on one exact output sample grid.

Mixing policy:

* every contribution is decoded/resampled by the existing exact-Audio-Stream
  decoder into a headroom-preserving normalized ``float32`` PCM on the same
  absolute output grid; the final output format conversion happens only after
  every contribution has been summed, so no contribution is quantized or clipped
  before mixing;
* contributions are summed at unity gain in an IEEE ``float64`` accumulator (no
  limiter, no normalization and no content-dependent gain);
* the final conversion to the requested ``AudioOutputSpec`` rounds to nearest
  (ties away from zero) and saturates integer formats to their representable
  range, so samples can never wrap; ``float32`` output is clamped to ``[-1, 1]``;
* zero contributions produce canonical silence on the same grid.
"""

from __future__ import annotations

from array import array
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange

from .audio_time import (
    AudioOutputSpec,
    AudioSampleFormat,
    audio_sample_index_at_or_after,
)
from .errors import _media_error
from .playback_audio import (
    AudioDecodeCancelled,
    DecodedAudioSegment,
    DecodedPCMBlock,
    PyAVAudioDecodeRequest,
    decode_audio_with_pyav,
)

_NORMALIZED_SAMPLE_BYTES = 4
_INT16_MIN = -32_768
_INT16_MAX = 32_767
_INT32_MIN = -2_147_483_648
_INT32_MAX = 2_147_483_647
_UINT8_SILENCE = 128
_UINT8_MIN = 0
_UINT8_MAX = 255


@dataclass(frozen=True, slots=True)
class AudioMixContribution:
    """One exact Audio Stream contribution over the request's Timeline range."""

    media_path: Path
    source_range: TimeRange
    binding: ContainerStreamBinding
    physical_first_presentation_time: Time
    source_sample_rate: int

    def __post_init__(self) -> None:
        try:
            path = Path(self.media_path)
        except TypeError as error:
            raise TypeError("media_path must be path-like") from error
        object.__setattr__(self, "media_path", path)
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("binding must be a ContainerStreamBinding")
        if self.binding.kind is not StreamKind.AUDIO:
            raise _media_error(
                "media_binding_kind_mismatch",
                "Mix contribution binding is not an audio binding",
            )
        if not isinstance(self.physical_first_presentation_time, Time):
            raise TypeError(
                "physical_first_presentation_time must be a Time"
            )
        if (
            isinstance(self.source_sample_rate, bool)
            or not isinstance(self.source_sample_rate, int)
            or self.source_sample_rate <= 0
        ):
            raise _media_error(
                "media_audio_timing_unavailable",
                "Mix contribution source_sample_rate must be positive",
            )


@dataclass(frozen=True, slots=True)
class AudioMixRequest:
    """One Timeline chunk with the ordered contributions that must be summed."""

    timeline_range: TimeRange
    output_spec: AudioOutputSpec
    contributions: tuple[AudioMixContribution, ...]
    block_target: Time = Time(1, 50)

    def __post_init__(self) -> None:
        if not isinstance(self.timeline_range, TimeRange):
            raise TypeError("timeline_range must be a TimeRange")
        if not isinstance(self.output_spec, AudioOutputSpec):
            raise TypeError("output_spec must be an AudioOutputSpec")
        contributions = tuple(self.contributions)
        if any(
            not isinstance(value, AudioMixContribution) for value in contributions
        ):
            raise TypeError(
                "contributions must contain AudioMixContribution values"
            )
        if any(
            value.source_range.duration != self.timeline_range.duration
            for value in contributions
        ):
            raise _media_error(
                "media_audio_mix_invalid",
                "Mix contribution durations must equal the Timeline range",
            )
        object.__setattr__(self, "contributions", contributions)
        if not isinstance(self.block_target, Time) or self.block_target <= Time.zero():
            raise ValueError("block_target must be a positive Time")


@dataclass(frozen=True, slots=True)
class MixedAudioChunk:
    """Mixed PCM for one Timeline chunk on the canonical absolute output grid."""

    timeline_range: TimeRange
    output_spec: AudioOutputSpec
    blocks: tuple[DecodedPCMBlock, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.timeline_range, TimeRange):
            raise TypeError("timeline_range must be a TimeRange")
        if not isinstance(self.output_spec, AudioOutputSpec):
            raise TypeError("output_spec must be an AudioOutputSpec")
        blocks = tuple(self.blocks)
        if any(not isinstance(block, DecodedPCMBlock) for block in blocks):
            raise TypeError("blocks must contain DecodedPCMBlock values")
        expected = audio_sample_index_at_or_after(
            self.timeline_range.start,
            self.output_spec.sample_rate,
        )
        for block in blocks:
            if block.output_start_frame != expected:
                raise _media_error(
                    "media_audio_mix_invalid",
                    "Mixed PCM blocks must be contiguous on the output grid",
                )
            expected = block.output_end_frame
        end = audio_sample_index_at_or_after(
            self.timeline_range.end,
            self.output_spec.sample_rate,
        )
        if expected != end:
            raise _media_error(
                "media_audio_mix_invalid",
                "Mixed PCM blocks must cover the canonical output window",
            )
        object.__setattr__(self, "blocks", blocks)

    @property
    def frame_count(self) -> int:
        return audio_sample_index_at_or_after(
            self.timeline_range.end,
            self.output_spec.sample_rate,
        ) - audio_sample_index_at_or_after(
            self.timeline_range.start,
            self.output_spec.sample_rate,
        )

    @property
    def payload(self) -> bytes:
        return b"".join(block.payload for block in self.blocks)


def bytes_per_output_frame(output_spec: AudioOutputSpec) -> int:
    bytes_per_sample = {
        AudioSampleFormat.UINT8: 1,
        AudioSampleFormat.INT16: 2,
        AudioSampleFormat.INT32: 4,
        AudioSampleFormat.FLOAT32: 4,
    }[output_spec.sample_format]
    return bytes_per_sample * output_spec.channel_count


def mix_pcm_payloads(
    payloads: tuple[bytes, ...],
    *,
    frame_count: int,
    output_spec: AudioOutputSpec,
) -> bytes:
    """Sum normalized float32 contributions and convert to ``output_spec``.

    Every payload must be interleaved ``float32`` normalized PCM covering exactly
    ``frame_count`` frames at ``output_spec.sample_rate`` and
    ``output_spec.channel_count``. The sum is accumulated in ``float64`` so a
    contribution's headroom is preserved until the single final conversion; an
    empty tuple produces canonical silence.
    """
    if (
        isinstance(frame_count, bool)
        or not isinstance(frame_count, int)
        or frame_count < 0
    ):
        raise ValueError("frame_count must be a non-negative integer")
    if not isinstance(output_spec, AudioOutputSpec):
        raise TypeError("output_spec must be an AudioOutputSpec")
    frozen = tuple(payloads)
    if any(not isinstance(payload, bytes) for payload in frozen):
        raise TypeError("payloads must contain bytes")
    expected_bytes = frame_count * output_spec.channel_count * _NORMALIZED_SAMPLE_BYTES
    for payload in frozen:
        if len(payload) != expected_bytes:
            raise _media_error(
                "media_audio_mix_invalid",
                "Contribution payload does not match the output window",
                details={
                    "expected_bytes": expected_bytes,
                    "actual_bytes": len(payload),
                },
            )
    return _mix_to_output(frozen, output_spec=output_spec, frame_count=frame_count)


def decode_and_mix_audio(
    request: AudioMixRequest,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> MixedAudioChunk:
    """Decode each ordered contribution and mix it onto the output grid."""
    if not isinstance(request, AudioMixRequest):
        raise TypeError("request must be an AudioMixRequest")
    is_cancelled = cancelled or _never_cancelled
    if is_cancelled():
        raise AudioDecodeCancelled()
    start_frame = audio_sample_index_at_or_after(
        request.timeline_range.start,
        request.output_spec.sample_rate,
    )
    end_frame = audio_sample_index_at_or_after(
        request.timeline_range.end,
        request.output_spec.sample_rate,
    )
    frame_count = end_frame - start_frame
    internal_spec = _normalized_output_spec(request.output_spec)
    payloads: list[bytes] = []
    for contribution in request.contributions:
        segment = decode_audio_with_pyav(
            _contribution_request(contribution, request, internal_spec),
            cancelled=is_cancelled,
        )
        payloads.append(_segment_payload(segment, frame_count))
    mixed = mix_pcm_payloads(
        tuple(payloads),
        frame_count=frame_count,
        output_spec=request.output_spec,
    )
    if is_cancelled():
        raise AudioDecodeCancelled()
    return MixedAudioChunk(
        timeline_range=request.timeline_range,
        output_spec=request.output_spec,
        blocks=_split_payload(
            mixed,
            start_frame=start_frame,
            end_frame=end_frame,
            output_spec=request.output_spec,
            block_target=request.block_target,
        ),
    )


def _normalized_output_spec(output_spec: AudioOutputSpec) -> AudioOutputSpec:
    return AudioOutputSpec(
        output_spec.sample_rate,
        output_spec.channel_count,
        AudioSampleFormat.FLOAT32,
    )


def _contribution_request(
    contribution: AudioMixContribution,
    request: AudioMixRequest,
    output_spec: AudioOutputSpec,
) -> PyAVAudioDecodeRequest:
    return PyAVAudioDecodeRequest(
        media_path=contribution.media_path,
        timeline_range=request.timeline_range,
        source_range=contribution.source_range,
        binding=contribution.binding,
        physical_first_presentation_time=(
            contribution.physical_first_presentation_time
        ),
        source_sample_rate=contribution.source_sample_rate,
        output_spec=output_spec,
        block_target=request.block_target,
    )


def _segment_payload(segment: DecodedAudioSegment, frame_count: int) -> bytes:
    if segment.window.output_frame_count != frame_count:
        raise _media_error(
            "media_audio_mix_invalid",
            "Decoded contribution does not cover the requested output window",
            details={
                "expected_frames": frame_count,
                "actual_frames": segment.window.output_frame_count,
            },
        )
    return b"".join(block.payload for block in segment.blocks)


def _mix_to_output(
    payloads: tuple[bytes, ...],
    *,
    output_spec: AudioOutputSpec,
    frame_count: int,
) -> bytes:
    item_count = frame_count * output_spec.channel_count
    totals = [0.0] * item_count
    for payload in payloads:
        samples = array("f")
        samples.frombytes(payload)
        for index, value in enumerate(samples):
            totals[index] += value
    if output_spec.sample_format is AudioSampleFormat.FLOAT32:
        mixed = array("f")
        for total in totals:
            mixed.append(-1.0 if total < -1.0 else 1.0 if total > 1.0 else total)
        return mixed.tobytes()
    if output_spec.sample_format is AudioSampleFormat.INT16:
        return _quantize_signed(totals, 32_768.0, _INT16_MIN, _INT16_MAX, "h")
    if output_spec.sample_format is AudioSampleFormat.INT32:
        return _quantize_signed(
            totals, 2_147_483_648.0, _INT32_MIN, _INT32_MAX, "i"
        )
    return _quantize_uint8(totals)


def _quantize_signed(
    totals: list[float],
    scale: float,
    minimum: int,
    maximum: int,
    typecode: str,
) -> bytes:
    mixed = array(typecode)
    for total in totals:
        value = _round_half_away(total * scale)
        if value < minimum:
            value = minimum
        elif value > maximum:
            value = maximum
        mixed.append(value)
    return mixed.tobytes()


def _quantize_uint8(totals: list[float]) -> bytes:
    mixed = array("B")
    for total in totals:
        value = _round_half_away(total * _UINT8_SILENCE) + _UINT8_SILENCE
        if value < _UINT8_MIN:
            value = _UINT8_MIN
        elif value > _UINT8_MAX:
            value = _UINT8_MAX
        mixed.append(value)
    return mixed.tobytes()


def _round_half_away(value: float) -> int:
    if value >= 0:
        return int(value + 0.5)
    return int(value - 0.5)


def _split_payload(
    payload: bytes,
    *,
    start_frame: int,
    end_frame: int,
    output_spec: AudioOutputSpec,
    block_target: Time,
) -> tuple[DecodedPCMBlock, ...]:
    frame_bytes = bytes_per_output_frame(output_spec)
    expected = (end_frame - start_frame) * frame_bytes
    if len(payload) != expected:
        raise _media_error(
            "media_audio_mix_invalid",
            "Mixed PCM payload length does not match the output window",
        )
    block_frames = max(
        1,
        audio_sample_index_at_or_after(block_target, output_spec.sample_rate),
    )
    blocks: list[DecodedPCMBlock] = []
    frame = start_frame
    while frame < end_frame:
        block_end = min(frame + block_frames, end_frame)
        byte_start = (frame - start_frame) * frame_bytes
        byte_end = (block_end - start_frame) * frame_bytes
        blocks.append(
            DecodedPCMBlock(frame, block_end, payload[byte_start:byte_end])
        )
        frame = block_end
    return tuple(blocks)


def _never_cancelled() -> bool:
    return False


__all__ = [
    "AudioMixContribution",
    "AudioMixRequest",
    "MixedAudioChunk",
    "bytes_per_output_frame",
    "decode_and_mix_audio",
    "mix_pcm_payloads",
]
