"""Local speech and pause evidence of one already-authorized audio stream.

Owner: ``movix.media``. This module turns one *source* audio range into the
speech/pause spans a talking-head cut needs. It is deliberately narrow:

* it never probes a container, never picks a stream and never touches a Project;
  the caller (:mod:`movix.app._ai_voiceover`) resolves the confirmed Audio
  Stream, its binding and its exact source range from committed facts;
* it decodes through the one shared Audio Stream execution
  (:func:`movix.media.playback_audio.decode_audio_with_pyav`), so a second
  decoder or a Python DSP re-implementation cannot exist;
* it returns read-only observations. Nothing here enters the Project, history,
  dirty state, revision or any persisted document, and nothing is uploaded;
* it holds bounded memory: a long take is measured chunk by chunk, so a
  three-minute recording costs the same peak memory as a ten-second one.

The measurement is an energy gate, not speech recognition and not an audio
event classifier. It is only allowed to answer "where is the signal above this
recording's own noise floor", which is exactly what a pause boundary needs. The
policy constants below are recorded in the result, so a caller can always say
which algorithm revision produced a span.

Public consumer: ``movix.app._ai_voiceover`` (the Assistant's voice-over cut
evidence step). This module is deliberately not part of ``movix.media.__all__``.
"""

from __future__ import annotations

from array import array
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from math import log10, sqrt
from pathlib import Path

from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange

from ._native import load_native_module
from .audio_time import AudioOutputSpec, AudioSampleFormat
from .errors import _media_error
from .playback_audio import (
    AudioDecodeCancelled,
    DecodedAudioSegment,
    PyAVAudioDecodeRequest,
    decode_audio_with_pyav,
)

__all__ = ()

#: Algorithm identity of every span this module produces.
SPEECH_EVIDENCE_POLICY = "movix.media.speech-evidence.v1"

#: Analysis grid of the energy gate. 20 ms resolves the pause boundaries of
#: ordinary speech closely enough to be snapped onto an edit frame later.
SPEECH_HOP = Time(1, 50)

#: Bounded decode window. One window is the only PCM this module ever holds.
SPEECH_CHUNK = Time.seconds(5)

#: A run shorter than this is not speech (a click or a plosive tail).
MIN_SPEECH_RUN = Time(3, 25)

#: A quiet run shorter than this is not a cuttable pause; it is held inside the
#: utterance so a cut never lands inside a sentence for a 100 ms breath.
MIN_PAUSE_RUN = Time(3, 20)

#: Hysteresis: a run must be sustained for this many hops before it changes
#: state, so a single quiet or loud hop cannot open or close a pause.
SUSTAIN_HOPS = 2

#: Bounded stabilisation passes of the two minimum-length rules below.
STABILISE_PASSES = 4

#: The gate is derived from the recording itself: ``floor`` and ``peak`` are
#: percentiles of the hop energies, and the threshold is the larger of
#: ``floor + margin`` and ``peak - range``. A quiet lav recording and a loud
#: room recording therefore get the same *relative* decision.
FLOOR_PERCENTILE = 0.10
PEAK_PERCENTILE = 0.90
THRESHOLD_FLOOR_MARGIN_DB = 8.0
THRESHOLD_RANGE_DB = 35.0

#: Analysis output grid. Speech evidence needs band-limited energy, not a
#: delivery signal: 16 kHz mono keeps a three-minute take under 12 MB of PCM.
SPEECH_OUTPUT_SPEC = AudioOutputSpec(16_000, 1, AudioSampleFormat.FLOAT32)


@dataclass(frozen=True, slots=True)
class SpeechAnalysisRequest:
    """One resolved source audio range to analyze.

    Every value comes from committed media facts; this module never derives a
    binding, a sample rate or a range on its own.
    """

    media_path: Path
    binding: ContainerStreamBinding
    physical_first_presentation_time: Time
    source_sample_rate: int
    source_range: TimeRange
    output_spec: AudioOutputSpec = SPEECH_OUTPUT_SPEC

    def __post_init__(self) -> None:
        try:
            path = Path(self.media_path)
        except TypeError as error:
            raise TypeError("media_path must be path-like") from error
        object.__setattr__(self, "media_path", path)
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("binding must be a ContainerStreamBinding")
        if self.binding.kind is not StreamKind.AUDIO:
            raise _media_error(
                "speech_evidence_binding_kind",
                "Speech evidence requires a saved audio binding",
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
                "speech_evidence_sample_rate_missing",
                "Speech evidence requires a positive source sample rate",
            )
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if self.source_range.duration < SPEECH_HOP:
            raise _media_error(
                "speech_evidence_range_too_short",
                "Speech evidence needs a range of at least one analysis hop",
            )
        if not isinstance(self.output_spec, AudioOutputSpec):
            raise TypeError("output_spec must be an AudioOutputSpec")
        if self.output_spec.sample_format is not AudioSampleFormat.FLOAT32:
            raise _media_error(
                "speech_evidence_output_format",
                "Speech evidence analyzes float32 PCM",
            )
        if self.output_spec.channel_count < 1:
            raise _media_error(
                "speech_evidence_output_format",
                "Speech evidence needs at least one output channel",
            )


@dataclass(frozen=True, slots=True)
class SpeechEvidenceAnalysis:
    """One measured speech/pause split of an analyzed source range.

    ``speech`` and ``pauses`` partition ``analyzed_range`` in order: every pause
    is a maximal quiet run of at least :data:`MIN_PAUSE_RUN`, so a cut placed
    anywhere inside one cannot clip a word. ``threshold_dbfs`` and the policy
    token are recorded so a reviewer can see why a boundary landed where it did.
    """

    analyzed_range: TimeRange
    speech: tuple[TimeRange, ...]
    pauses: tuple[TimeRange, ...]
    hop: Time
    threshold_dbfs: float
    noise_floor_dbfs: float
    policy: str = SPEECH_EVIDENCE_POLICY

    def __post_init__(self) -> None:
        if not isinstance(self.analyzed_range, TimeRange):
            raise TypeError("analyzed_range must be a TimeRange")
        if not isinstance(self.hop, Time) or self.hop <= Time.zero():
            raise TypeError("hop must be a positive Time")
        if not isinstance(self.policy, str) or not self.policy:
            raise TypeError("policy must be a non-empty string")
        for name in ("speech", "pauses"):
            values = getattr(self, name)
            if not isinstance(values, tuple) or any(
                not isinstance(value, TimeRange) for value in values
            ):
                raise TypeError(f"{name} must be a tuple of TimeRange values")
            for span in values:
                if (
                    span.start < self.analyzed_range.start
                    or span.end > self.analyzed_range.end
                ):
                    raise ValueError("a span lies outside the analyzed range")

    @property
    def speech_duration(self) -> Time:
        total = Time.zero()
        for span in self.speech:
            total += span.duration
        return total

    @property
    def has_speech(self) -> bool:
        return bool(self.speech)

    def pause_containing(self, time: Time) -> TimeRange | None:
        """The measured pause that strictly contains ``time``, if any."""

        if not isinstance(time, Time):
            raise TypeError("time must be a Time")
        for span in self.pauses:
            if span.contains_strict(time):
                return span
        return None

    def nearest_pause(self, time: Time) -> TimeRange | None:
        """The pause whose span is closest to ``time`` (ties: earlier one)."""

        if not isinstance(time, Time):
            raise TypeError("time must be a Time")
        best: TimeRange | None = None
        best_distance: Time | None = None
        for span in self.pauses:
            if span.contains(time):
                return span
            distance = (
                span.start - time if time < span.start else time - span.end
            )
            if best_distance is None or distance < best_distance:
                best, best_distance = span, distance
        return best


def analyze_speech_evidence(
    request: SpeechAnalysisRequest,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> SpeechEvidenceAnalysis:
    """Measure the speech and pause spans of one source audio range.

    Decoding runs chunk by chunk on the absolute source grid, so the returned
    spans are source presentation times of the stream the caller resolved. A
    cancelled decode raises :class:`~movix.media.AudioDecodeCancelled`; a
    recording with no signal above its own noise floor returns no speech and no
    paused spans rather than inventing boundaries.
    """

    if not isinstance(request, SpeechAnalysisRequest):
        raise TypeError("request must be a SpeechAnalysisRequest")
    if cancelled is not None and not callable(cancelled):
        raise TypeError("cancelled must be callable or None")
    stop = cancelled if cancelled is not None else _never_cancelled
    energy = _HopEnergy(request.output_spec, stop)
    mixer = load_native_module().NativeAudioMixer()
    try:
        offset = Time.zero()
        total = request.source_range.duration
        while offset < total:
            if stop():
                raise AudioDecodeCancelled()
            remaining = total - offset
            duration = SPEECH_CHUNK if remaining > SPEECH_CHUNK else remaining
            chunk_start = request.source_range.start + offset
            decoded = decode_audio_with_pyav(
                PyAVAudioDecodeRequest(
                    media_path=request.media_path,
                    timeline_range=TimeRange(offset, duration),
                    source_range=TimeRange(chunk_start, duration),
                    binding=request.binding,
                    physical_first_presentation_time=(
                        request.physical_first_presentation_time
                    ),
                    source_sample_rate=request.source_sample_rate,
                    output_spec=request.output_spec,
                    block_target=SPEECH_HOP,
                ),
                cancelled=stop,
                mixer=mixer,
            )
            energy.feed(decoded)
            offset += duration
    finally:
        mixer.close()
    return energy.result(request.source_range)


class _HopEnergy:
    """Accumulates per-hop mean square while decoding chunk by chunk."""

    def __init__(
        self,
        output_spec: AudioOutputSpec,
        cancelled: Callable[[], bool],
    ) -> None:
        self._cancelled = cancelled
        self._channels = output_spec.channel_count
        self._sample_rate = output_spec.sample_rate
        self._hop_frames = _frames_for(SPEECH_HOP, self._sample_rate)
        self._hop = Time(self._hop_frames, self._sample_rate)
        self._energies: list[float] = []
        self._carry = 0.0
        self._carry_frames = 0

    def feed(self, decoded: DecodedAudioSegment) -> None:
        """Consume one decoded window, keeping at most one partial hop."""

        for block in decoded.blocks:
            payload = block.payload
            if not payload:
                continue
            samples = array("f")
            samples.frombytes(payload)
            if len(samples) % self._channels:
                raise _media_error(
                    "speech_evidence_pcm_shape",
                    "Decoded PCM is not a whole number of output frames",
                )
            if self._channels > 1:
                mono = array("f", bytes(4 * (len(samples) // self._channels)))
                for index in range(len(mono)):
                    base = index * self._channels
                    total = 0.0
                    for channel in range(self._channels):
                        total += samples[base + channel]
                    mono[index] = total / self._channels
                samples = mono
            for value in samples:
                self._carry += value * value
                self._carry_frames += 1
                if self._carry_frames == self._hop_frames:
                    self._energies.append(self._carry / self._hop_frames)
                    self._carry = 0.0
                    self._carry_frames = 0
            if self._cancelled():
                raise AudioDecodeCancelled()

    def result(self, analyzed_range: TimeRange) -> SpeechEvidenceAnalysis:
        """Classify the accumulated hops and derive the spans."""

        if self._carry_frames:
            # A trailing partial hop is measured over the frames it really has,
            # so the last hop of a range is never a fabricated full window.
            self._energies.append(self._carry / self._carry_frames)
            self._carry = 0.0
            self._carry_frames = 0
        if not self._energies:
            return SpeechEvidenceAnalysis(
                analyzed_range=analyzed_range,
                speech=(),
                pauses=(),
                hop=self._hop,
                threshold_dbfs=0.0,
                noise_floor_dbfs=0.0,
            )
        levels = [_to_dbfs(value) for value in self._energies]
        ordered = sorted(levels)
        floor = _percentile(ordered, FLOOR_PERCENTILE)
        peak = _percentile(ordered, PEAK_PERCENTILE)
        threshold = max(
            floor + THRESHOLD_FLOOR_MARGIN_DB,
            peak - THRESHOLD_RANGE_DB,
        )
        active = _stabilise(
            _hysteresis(levels, threshold),
            self._hop,
        )
        speech, pauses = _partition(active, analyzed_range, self._hop)
        return SpeechEvidenceAnalysis(
            analyzed_range=analyzed_range,
            speech=speech,
            pauses=pauses,
            hop=self._hop,
            threshold_dbfs=threshold,
            noise_floor_dbfs=floor,
        )


def _never_cancelled() -> bool:
    return False


def _frames_for(duration: Time, sample_rate: int) -> int:
    frames = int(duration.to_fraction() * sample_rate)
    return frames if frames > 0 else 1


def _to_dbfs(mean_square: float) -> float:
    """Convert a mean square of normalized float32 samples to dBFS."""

    if mean_square <= 0.0:
        return -120.0
    rms = sqrt(mean_square)
    if rms <= 0.0:
        return -120.0
    return max(-120.0, 20.0 * log10(rms))


def _percentile(ordered: list[float], fraction: float) -> float:
    if not ordered:
        return -120.0
    position = int(round((len(ordered) - 1) * fraction))
    position = max(0, min(len(ordered) - 1, position))
    return ordered[position]


def _hysteresis(levels: list[float], threshold: float) -> list[bool]:
    """Classify hops, requiring a sustained run before a state changes."""

    active = [level >= threshold for level in levels]
    settled = list(active)
    index = 0
    while index < len(active):
        run_end = index
        while run_end < len(active) and active[run_end] == active[index]:
            run_end += 1
        if run_end - index < SUSTAIN_HOPS:
            fill = not active[index]
            for position in range(index, run_end):
                settled[position] = fill
        index = run_end
    return settled


def _stabilise(active: list[bool], hop: Time) -> list[bool]:
    """Apply the minimum speech run and minimum pause run rules.

    A too-short quiet run is held inside the utterance (a breath is not a cut
    point) and a too-short loud run is treated as a click. The two rules can
    feed each other, so they are applied together a bounded number of times;
    the result is a run list where every remaining state change is at least the
    duration that state requires.
    """

    current = list(active)
    for _ in range(STABILISE_PASSES):
        changed = False
        index = 0
        while index < len(current):
            run_end = index
            while run_end < len(current) and current[run_end] == current[index]:
                run_end += 1
            duration = Time(hop.value * (run_end - index), hop.timescale)
            required = MIN_SPEECH_RUN if current[index] else MIN_PAUSE_RUN
            if duration < required:
                fill = not current[index]
                for position in range(index, run_end):
                    current[position] = fill
                changed = True
            index = run_end
        if not changed:
            break
    return current


def _partition(
    active: list[bool],
    analyzed_range: TimeRange,
    hop: Time,
) -> tuple[tuple[TimeRange, ...], tuple[TimeRange, ...]]:
    """Split the stabilized classification into speech and pause ranges."""

    speech: list[TimeRange] = []
    pauses: list[TimeRange] = []
    index = 0
    while index < len(active):
        run_end = index
        while run_end < len(active) and active[run_end] == active[index]:
            run_end += 1
        start = analyzed_range.start + Time(
            hop.value * index,
            hop.timescale,
        )
        end = analyzed_range.start + Time(hop.value * run_end, hop.timescale)
        if end > analyzed_range.end:
            end = analyzed_range.end
        if end > start:
            span = TimeRange.from_start_end(start, end)
            if active[index]:
                speech.append(span)
            else:
                pauses.append(span)
        index = run_end
    return tuple(speech), tuple(pauses)
