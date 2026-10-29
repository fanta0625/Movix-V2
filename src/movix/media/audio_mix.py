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
* a contribution then runs its **fixed insert chain** (equalizer, then
  compressor) on that grid, followed by the Clip fade envelope and the
  Program-composed ``element + track`` gain. Stateful chain state is carried by
  the native mix session across *adjacent* windows of the same contribution, and
  resets deterministically on any jump (seek, scrub, tab switch, EOS restart);
* contributions are summed in an IEEE ``float64`` accumulator;
* the Sequence-owned Program limiter runs once on the summed signal, before the
  final conversion, so it bounds the peaks the Program actually delivers;
* the final conversion to the requested ``AudioOutputSpec`` rounds to nearest
  (ties away from zero) and saturates integer formats to their representable
  range, so samples can never wrap; ``float32`` output is clamped to ``[-1, 1]``;
* zero contributions produce canonical silence on the same grid.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from fractions import Fraction
from dataclasses import dataclass
from pathlib import Path

from movix.core import (
    AudioCompressor,
    AudioElementEffects,
    AudioEqualizer,
    AudioEqBand,
    AudioFadeEnvelope,
    AudioLimiter,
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
    clip_id: str = ""
    element_id: str = ""
    effects: AudioElementEffects | None = None

    @property
    def state_key(self) -> str:
        """Identity that carries stateful insert-chain DSP across windows."""

        if not self.clip_id and not self.element_id:
            return f"{self.track_id}|{self.media_path}"
        return f"{self.clip_id}|{self.element_id}"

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
        if self.effects is not None and not isinstance(
            self.effects, AudioElementEffects
        ):
            raise TypeError("effects must be AudioElementEffects or None")


@dataclass(frozen=True, slots=True)
class AudioMixRequest:
    """One Timeline chunk with the ordered contributions that must be summed."""

    timeline_range: TimeRange
    output_spec: AudioOutputSpec
    contributions: tuple[AudioMixContribution, ...]
    block_target: Time = Time(1, 50)
    limiter: AudioLimiter | None = None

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
        if self.limiter is not None and not isinstance(self.limiter, AudioLimiter):
            raise TypeError("limiter must be an AudioLimiter or None")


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
        [
            (
                value.track_id,
                value.state_key,
                float(value.level_db),
                _fade_envelope_frames(value, request),
                _equalizer_parameters(value.effects),
                _compressor_parameters(value.effects),
            )
            for value in request.contributions
        ],
        _limiter_parameters(request.limiter),
        start_frame,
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


def _equalizer_parameters(
    effects: AudioElementEffects | None,
) -> tuple[float, ...] | None:
    """Flatten one equalizer stage for the shared native kernel."""

    if effects is None or effects.equalizer is None:
        return None
    equalizer = effects.equalizer
    values: list[float] = []
    for band in equalizer.bands:
        values.extend(
            (
                float(band.frequency_hz),
                float(band.gain_db),
                float(band.q),
            )
        )
    values.append(equalizer.enabled)
    return tuple(values)


def _compressor_parameters(
    effects: AudioElementEffects | None,
) -> tuple[float, ...] | None:
    """Flatten one compressor stage for the shared native kernel."""

    if effects is None or effects.compressor is None:
        return None
    compressor = effects.compressor
    return (
        float(compressor.threshold_db),
        float(compressor.ratio),
        float(compressor.attack_ms),
        float(compressor.release_ms),
        float(compressor.knee_db),
        float(compressor.makeup_db),
        compressor.enabled,
    )


def _limiter_parameters(
    limiter: AudioLimiter | None,
) -> tuple[float, float] | None:
    """Flatten the Program limiter, or ``None`` when the Program is unprocessed."""

    if limiter is None or limiter.is_identity:
        return None
    return (float(limiter.ceiling_db), float(limiter.release_ms))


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


def create_audio_mix_session() -> object:
    """Create one shared DSP session that carries state across adjacent windows.

    Preview keeps one session per playback session, Export keeps one per job and
    loudness analysis keeps one per measurement. The session owns the decode
    cache *and* the stateful insert-chain/limiter state, so consecutive windows of
    the same contribution continue one stream instead of restarting it.
    """

    return load_native_module().NativeAudioMixer()


def _never_cancelled() -> bool:
    return False


def _rational(value: Fraction) -> list[int]:
    return [value.numerator, value.denominator]


def _decode_rational(value: object, *, field: str) -> Fraction:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or any(isinstance(item, bool) or not isinstance(item, int) for item in value)
        or value[1] == 0
    ):
        raise _media_error(
            "media_audio_effect_invalid",
            "Audio effect transport has an invalid exact rational",
            details={"field": field},
        )
    return Fraction(value[0], value[1])


def encode_audio_effects(effects: AudioElementEffects | None) -> str | None:
    """Encode the Element insert chain for the native demand transport.

    The native audio executor only *carries* this value: it never parses or
    interprets it, and the same canonical transport is decoded back into the
    Core value before any DSP runs. There is therefore exactly one effect model,
    owned by Core, and no second audible definition.
    """

    if effects is None:
        return None
    document: dict[str, object] = {}
    if effects.equalizer is not None:
        equalizer = effects.equalizer
        document["equalizer"] = {
            "enabled": equalizer.enabled,
            "bands": [
                {
                    "frequency_hz": _rational(band.frequency_hz),
                    "gain_db": _rational(band.gain_db),
                    "q": _rational(band.q),
                }
                for band in equalizer.bands
            ],
        }
    if effects.compressor is not None:
        compressor = effects.compressor
        document["compressor"] = {
            "enabled": compressor.enabled,
            "threshold_db": _rational(compressor.threshold_db),
            "ratio": _rational(compressor.ratio),
            "attack_ms": _rational(compressor.attack_ms),
            "release_ms": _rational(compressor.release_ms),
            "knee_db": _rational(compressor.knee_db),
            "makeup_db": _rational(compressor.makeup_db),
        }
    return json.dumps(document, sort_keys=True, separators=(",", ":"))


def decode_audio_effects(text: str | None) -> AudioElementEffects | None:
    """Decode the transported insert chain back into the Core value."""

    if text is None:
        return None
    try:
        document = json.loads(text)
    except (TypeError, ValueError) as error:
        raise _media_error(
            "media_audio_effect_invalid",
            "Audio effect transport is not canonical JSON",
        ) from error
    if not isinstance(document, dict):
        raise _media_error(
            "media_audio_effect_invalid",
            "Audio effect transport must be a mapping",
        )
    equalizer = None
    raw_equalizer = document.get("equalizer")
    if raw_equalizer is not None:
        if not isinstance(raw_equalizer, dict):
            raise _media_error(
                "media_audio_effect_invalid",
                "Equalizer transport must be a mapping",
            )
        bands = raw_equalizer.get("bands")
        if not isinstance(bands, list) or len(bands) != 3:
            raise _media_error(
                "media_audio_effect_invalid",
                "Equalizer transport must carry three bands",
            )
        values = []
        for band in bands:
            if not isinstance(band, dict):
                raise _media_error(
                    "media_audio_effect_invalid",
                    "Equalizer band transport must be a mapping",
                )
            values.append(
                AudioEqBand(
                    frequency_hz=_decode_rational(
                        band.get("frequency_hz"), field="frequency_hz"
                    ),
                    gain_db=_decode_rational(
                        band.get("gain_db"), field="gain_db"
                    ),
                    q=_decode_rational(band.get("q"), field="q"),
                )
            )
        equalizer = AudioEqualizer(
            low_shelf=values[0],
            peaking=values[1],
            high_shelf=values[2],
            enabled=bool(raw_equalizer.get("enabled", True)),
        )
    compressor = None
    raw_compressor = document.get("compressor")
    if raw_compressor is not None:
        if not isinstance(raw_compressor, dict):
            raise _media_error(
                "media_audio_effect_invalid",
                "Compressor transport must be a mapping",
            )
        compressor = AudioCompressor(
            threshold_db=_decode_rational(
                raw_compressor.get("threshold_db"), field="threshold_db"
            ),
            ratio=_decode_rational(raw_compressor.get("ratio"), field="ratio"),
            attack_ms=_decode_rational(
                raw_compressor.get("attack_ms"), field="attack_ms"
            ),
            release_ms=_decode_rational(
                raw_compressor.get("release_ms"), field="release_ms"
            ),
            knee_db=_decode_rational(
                raw_compressor.get("knee_db"), field="knee_db"
            ),
            makeup_db=_decode_rational(
                raw_compressor.get("makeup_db"), field="makeup_db"
            ),
            enabled=bool(raw_compressor.get("enabled", True)),
        )
    return AudioElementEffects(equalizer=equalizer, compressor=compressor)


def encode_audio_limiter(limiter: AudioLimiter | None) -> str | None:
    """Encode the Sequence-owned Program limiter for the demand transport."""

    if limiter is None:
        return None
    return json.dumps(
        {
            "enabled": limiter.enabled,
            "ceiling_db": _rational(limiter.ceiling_db),
            "release_ms": _rational(limiter.release_ms),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def decode_audio_limiter(text: str | None) -> AudioLimiter | None:
    """Decode the transported Program limiter back into the Core value."""

    if text is None:
        return None
    try:
        document = json.loads(text)
    except (TypeError, ValueError) as error:
        raise _media_error(
            "media_audio_effect_invalid",
            "Program limiter transport is not canonical JSON",
        ) from error
    if not isinstance(document, dict):
        raise _media_error(
            "media_audio_effect_invalid",
            "Program limiter transport must be a mapping",
        )
    return AudioLimiter(
        ceiling_db=_decode_rational(
            document.get("ceiling_db"), field="ceiling_db"
        ),
        release_ms=_decode_rational(
            document.get("release_ms"), field="release_ms"
        ),
        enabled=bool(document.get("enabled", False)),
    )


__all__ = [
    "AudioMixContribution",
    "AudioMixRequest",
    "MixedAudioChunk",
    "bytes_per_output_frame",
    "create_audio_mix_session",
    "decode_and_mix_audio",
    "decode_audio_effects",
    "decode_audio_limiter",
    "encode_audio_effects",
    "encode_audio_limiter",
    "mix_pcm_payloads",
]
