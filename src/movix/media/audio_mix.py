"""Shared exact-Audio-Stream mixing for Program Preview and Export.

This module owns the shared program-audio mixing *public API and orchestration*.
Its decode/resample/mix **execution** is the single Rust DSP owner
(``movix._native.NativeAudioMixer`` in ``native/movix_native/src/audio.rs``);
this module keeps the pure value DTOs and the thin adapters that map one
``AudioMixRequest`` onto that owner. It consumes the ordered, already-decided
audio contributions produced by ``movix.program`` and never inspects the
Project, Timeline or media controls. Program keeps contribution selection,
ordering and source mapping; the shared DSP only executes the resulting
contributions on one exact output sample grid.

Mixing policy:

* every contribution is decoded/resampled by the existing exact-Audio-Stream
  decoder into a headroom-preserving normalized ``float32`` PCM on the same
  absolute output grid; the final output format conversion happens only after
  every contribution has been summed, so no contribution is quantized or clipped
  before mixing;
* contributions apply the Program-decided dB gain and sum in an IEEE
  ``float64`` accumulator (no
  limiter, no normalization and no content-dependent gain);
* the final conversion to the requested ``AudioOutputSpec`` rounds to nearest
  (ties away from zero) and saturates integer formats to their representable
  range, so samples can never wrap; ``float32`` output is clamped to ``[-1, 1]``;
* zero contributions produce canonical silence on the same grid.
"""

from __future__ import annotations

from collections.abc import Callable
from fractions import Fraction
from dataclasses import dataclass
from pathlib import Path

from movix.core import (
    AudioFadeEnvelope,
    ContainerStreamBinding,
    StreamKind,
    Time,
    TimeRange,
)

from ._native import load_native_module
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


@dataclass(frozen=True, slots=True)
class AudioMixContribution:
    """One exact Audio Stream contribution over the request's Timeline range."""

    media_path: Path
    source_range: TimeRange
    binding: ContainerStreamBinding
    physical_first_presentation_time: Time
    source_sample_rate: int
    track_id: str = ""
    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None
    fade: AudioFadeEnvelope | None = None
    speed: Fraction = Fraction(1)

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
        if self.fade is not None and not isinstance(self.fade, AudioFadeEnvelope):
            raise TypeError("fade must be an AudioFadeEnvelope or None")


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
            Time.seconds(
                self.timeline_range.duration.to_fraction() * value.speed
            )
            != value.source_range.duration
            for value in contributions
        ):
            raise _media_error(
                "media_audio_mix_invalid",
                "Mix contribution durations must match the Timeline range at "
                "the contribution speed",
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
    ``output_spec.channel_count``. The single shared Rust kernel accumulates in
    ``float64`` so a contribution's headroom is preserved until the final
    conversion; an empty tuple produces canonical silence.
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
    return load_native_module().NativeAudioMixer().mix_pcm_payloads(
        list(frozen),
        frame_count,
        output_spec.sample_rate,
        output_spec.channel_count,
        output_spec.sample_format.value,
    )


def decode_and_mix_audio(
    request: AudioMixRequest,
    *,
    cancelled: Callable[[], bool] | None = None,
    mixer: object | None = None,
) -> MixedAudioChunk:
    """Decode each ordered contribution and mix it onto the output grid.

    ``mixer`` optionally supplies the caller-owned native DSP session owner so
    consecutive chunks of the same sources reuse their open containers; when
    omitted each contribution keeps the previous per-call open semantics.
    """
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
            mixer=mixer,
        )
        payloads.append(_segment_payload(segment, frame_count))
    block_frames = max(
        1, audio_sample_index_at_or_after(
            request.block_target, request.output_spec.sample_rate,
        ),
    )
    native_mixer = mixer or load_native_module().NativeAudioMixer()
    mixed, peaks = native_mixer.mix_controlled_pcm(
        payloads,
        [(value.track_id, float(value.level_db))
         for value in request.contributions],
        [
            _fade_envelope_frames(value, request)
            for value in request.contributions
        ],
        frame_count,
        request.output_spec.sample_rate,
        request.output_spec.channel_count,
        request.output_spec.sample_format.value,
        block_frames,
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
            peaks=peaks,
        ),
    )


def _fade_envelope_frames(
    contribution: AudioMixContribution,
    request: AudioMixRequest,
) -> tuple[int, int, int, int] | None:
    """Express one Clip fade envelope on the request's output frame grid.

    The four indices are relative to the mixed window's first output frame, so
    the shared DSP can apply the exact per-sample ramp without knowing about
    Timeline time. The head ramp starts at the Clip's visible start and ends at
    ``start + fade_in``; the tail ramp starts at ``end - fade_out`` and ends at
    the Clip's visible end. Zero durations collapse to the anchor itself.
    """

    fade = contribution.fade
    if fade is None:
        return None
    rate = request.output_spec.sample_rate
    window_start = audio_sample_index_at_or_after(
        request.timeline_range.start, rate
    )
    start = audio_sample_index_at_or_after(fade.clip_range.start, rate)
    end = audio_sample_index_at_or_after(fade.clip_range.end, rate)
    if fade.fade.fade_in > Time.zero():
        fade_in_end = audio_sample_index_at_or_after(
            fade.clip_range.start + fade.fade.fade_in, rate
        )
    else:
        fade_in_end = start
    if fade.fade.fade_out > Time.zero():
        fade_out_start = audio_sample_index_at_or_after(
            fade.clip_range.end - fade.fade.fade_out, rate
        )
    else:
        fade_out_start = end
    return (
        start - window_start,
        fade_in_end - window_start,
        fade_out_start - window_start,
        end - window_start,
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
        channels=contribution.channels,
        speed=contribution.speed,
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


def _split_payload(
    payload: bytes,
    *,
    start_frame: int,
    end_frame: int,
    output_spec: AudioOutputSpec,
    block_target: Time,
    peaks: list,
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
            DecodedPCMBlock(
                frame, block_end, payload[byte_start:byte_end],
                tuple((track, tuple(values))
                      for track, values in peaks[len(blocks)]),
            )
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
