"""Loudness and peak measurement of one Audio Element's program window.

Owner: ``movix.media``. This module is the *only* loudness measurement path: it
decodes and mixes the exact Element window through the shared Preview/Export
mixer (:func:`~movix.media.audio_mix.decode_and_mix_audio`) and feeds that PCM to
the one native BS.1770 meter. A second decode path, a second effect chain or a
Python DSP implementation therefore cannot exist, and a measurement always
describes the signal the user actually hears.

Scope owned here:

* the measurement window is one explicit Audio Element's own program range, with
  the Element's insert chain and the Program-composed ``element + track`` gain;
* the Program limiter is **not** applied, because the measurement describes the
  Element's contribution to the mix balance rather than the final delivery;
* the output grid is the Program stereo delivery grid, so Preview and Export
  measure the same grid;
* results are read-only observations. They never enter the Project, history,
  dirty state or the frozen Export request.

The caller (``movix.app``) owns identity, cancellation and staleness; this
module only turns one already-resolved job into one immutable result.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from movix.core import (
    AudioElementEffects,
    AudioFadeEnvelope,
    ContainerStreamBinding,
    Time,
    TimeRange,
)

from ._native import load_native_module
from .audio_mix import (
    AudioMixContribution,
    AudioMixRequest,
    AudioDecodeCancelled,
    decode_and_mix_audio,
)
from .audio_time import AudioOutputSpec, AudioSampleFormat
from .errors import _media_error

#: Program delivery grid of this generation (stereo, 48 kHz, normalized floats).
LOUDNESS_OUTPUT_SPEC = AudioOutputSpec(48_000, 2, AudioSampleFormat.FLOAT32)

#: Internal decode chunk. Analysis is bounded-memory: it never holds the whole
#: window PCM, so a long dialogue take is measured in the same peak memory as a
#: short one.
LOUDNESS_BLOCK_TARGET = Time(1, 2)


@dataclass(frozen=True, slots=True)
class AudioLoudnessJob:
    """One already-resolved Element window to measure."""

    media_path: Path
    binding: ContainerStreamBinding
    physical_first_presentation_time: Time
    source_sample_rate: int
    source_range: TimeRange
    timeline_range: TimeRange
    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None
    fade: AudioFadeEnvelope | None = None
    effects: AudioElementEffects | None = None
    speed: Fraction = Fraction(1)
    clip_id: str = ""
    element_id: str = ""
    #: The Element's own persistent level, i.e. the intent a normalization
    #: writes. ``level_db`` is the Program-composed ``element + track`` gain the
    #: measurement must apply, so the two are deliberately separate: using the
    #: composed gain as the normalization basis would count the Track level twice.
    element_level_db: Fraction | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "media_path", Path(self.media_path))
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if not isinstance(self.timeline_range, TimeRange):
            raise TypeError("timeline_range must be a TimeRange")
        if self.element_level_db is None:
            object.__setattr__(self, "element_level_db", self.level_db)
        if not isinstance(self.speed, Fraction) or isinstance(self.speed, bool):
            raise TypeError("speed must be an exact Fraction")
        if self.speed <= 0:
            raise _media_error(
                "media_audio_loudness_invalid",
                "Loudness job speed must be greater than zero",
            )
        # A retimed Element consumes ``speed`` times as much source as its
        # program window: the equal-duration rule is defined on that mapping, not
        # on the raw source duration.
        if (
            Time.seconds(
                self.timeline_range.duration.to_fraction() * self.speed
            )
            != self.source_range.duration
        ):
            raise _media_error(
                "media_audio_loudness_invalid",
                "Loudness source window must equal the timeline window at the "
                "Element speed",
            )
        if self.fade is not None and not isinstance(
            self.fade, AudioFadeEnvelope
        ):
            raise TypeError("fade must be an AudioFadeEnvelope or None")
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("binding must be a ContainerStreamBinding")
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
                "media_audio_loudness_invalid",
                "Loudness job needs a positive source sample rate",
            )
        if self.timeline_range.duration <= Time.zero():
            raise _media_error(
                "media_audio_loudness_invalid",
                "Loudness job needs a positive window",
            )


@dataclass(frozen=True, slots=True)
class AudioLoudnessMeasurement:
    """Immutable BS.1770 facts of one Element window.

    ``integrated_lufs`` is ``None`` when the window has no gating block above the
    absolute gate (silence, or shorter than one 400 ms block). Silence is never
    reported as a very quiet number and never normalized against.
    """

    integrated_lufs: float | None
    sample_peak_db: float
    true_peak_db: float
    block_count: int
    gated_block_count: int
    timeline_range: TimeRange
    duration: Time
    level_db: Fraction
    clip_id: str = ""
    element_id: str = ""

    @property
    def has_loudness(self) -> bool:
        """Whether the window produced at least one gated gating block."""

        return self.integrated_lufs is not None


class AudioLoudnessCancelled(Exception):
    """Raised internally when the caller cancelled a measurement."""


def measure_audio_loudness(
    job: AudioLoudnessJob,
    *,
    cancelled: Callable[[], bool] | None = None,
    mixer: object | None = None,
) -> AudioLoudnessMeasurement:
    """Measure one Element window on the Program delivery grid.

    The window is decoded in bounded chunks through the shared mixer and fed to
    one incremental meter, so a cancelled analysis stops after at most one chunk.
    """

    if not isinstance(job, AudioLoudnessJob):
        raise TypeError("job must be an AudioLoudnessJob")
    is_cancelled = cancelled or _never_cancelled
    native = load_native_module()
    session = mixer or native.NativeAudioMixer()
    meter = native.NativeLoudnessMeter(
        LOUDNESS_OUTPUT_SPEC.sample_rate,
        LOUDNESS_OUTPUT_SPEC.channel_count,
    )
    remaining = job.timeline_range
    while remaining.duration > Time.zero():
        if is_cancelled():
            raise AudioLoudnessCancelled()
        chunk = min(remaining.duration, LOUDNESS_BLOCK_TARGET)
        window = TimeRange(remaining.start, chunk)
        consumed = chunk.to_fraction() * job.speed
        request = AudioMixRequest(
            timeline_range=window,
            output_spec=LOUDNESS_OUTPUT_SPEC,
            contributions=(
                AudioMixContribution(
                    media_path=job.media_path,
                    source_range=TimeRange(
                        job.source_range.start
                        + Time.seconds(
                            (remaining.start - job.timeline_range.start)
                            .to_fraction()
                            * job.speed
                        ),
                        Time.seconds(consumed),
                    ),
                    binding=job.binding,
                    physical_first_presentation_time=(
                        job.physical_first_presentation_time
                    ),
                    source_sample_rate=job.source_sample_rate,
                    level_db=job.level_db,
                    channels=job.channels,
                    fade=job.fade,
                    effects=job.effects,
                    speed=job.speed,
                    clip_id=job.clip_id,
                    element_id=job.element_id,
                ),
            ),
            block_target=chunk,
        )
        try:
            mixed = decode_and_mix_audio(
                request,
                cancelled=is_cancelled,
                mixer=session,
            )
        except AudioDecodeCancelled as error:
            raise AudioLoudnessCancelled() from error
        meter.feed(mixed.payload)
        if window.end >= remaining.end:
            break
        remaining = TimeRange(window.end, remaining.end - window.end)
    if is_cancelled():
        raise AudioLoudnessCancelled()
    integrated, sample_peak_db, true_peak_db, blocks, gated = meter.finish()
    return AudioLoudnessMeasurement(
        integrated_lufs=integrated,
        sample_peak_db=sample_peak_db,
        true_peak_db=true_peak_db,
        block_count=int(blocks),
        gated_block_count=int(gated),
        timeline_range=job.timeline_range,
        duration=job.timeline_range.duration,
        level_db=job.level_db,
        clip_id=job.clip_id,
        element_id=job.element_id,
    )


def _never_cancelled() -> bool:
    return False


__all__ = [
    "AudioLoudnessCancelled",
    "AudioLoudnessJob",
    "AudioLoudnessMeasurement",
    "LOUDNESS_BLOCK_TARGET",
    "LOUDNESS_OUTPUT_SPEC",
    "measure_audio_loudness",
]
