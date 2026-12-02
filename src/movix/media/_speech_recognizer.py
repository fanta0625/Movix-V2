"""Local speech recognition of one already-authorized audio stream.

Owner: ``movix.media``. It turns one *source* audio range into timed transcript
lines, on this machine, with no network and no third-party import at module
import time:

* the audio is decoded by the one shared Audio Stream execution
  (:func:`movix.media.playback_audio.decode_audio_with_pyav`), chunk by chunk,
  exactly like the pause analysis, so Movix keeps a single audio decoder and a
  single source-time mapping. The requested range starts at the Audio Stream's
  own first presentation time, so a take whose audio starts later than its
  container still produces source presentation times;
* the recogniser itself is ``faster-whisper`` (CTranslate2, CPU ``int8``),
  loaded from an already published model directory with ``local_files_only``:
  it never resolves a model over the network and never reads a repository;
* every timestamp the recogniser reports is clamped into the analyzed range,
  quantised to the analysis grid and made strictly ordered, so a recogniser
  that emits an overlap or a negative instant cannot create a cue outside the
  take;
* the output is read-only. It enters no Project, history, dirty state or
  revision, and no audio, path or file name leaves the device.

The recogniser is injectable (:data:`SpeechRecognizerPort`) so deterministic
tests and the product use the same decode, clamping and mapping code; only the
inference is replaced.
"""

from __future__ import annotations

from array import array
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from pathlib import Path
from typing import Protocol

from movix.core import Time, TimeRange

from ._native import load_native_module
from ._speech_evidence import (
    SPEECH_OUTPUT_SPEC,
    SpeechAnalysisRequest,
)
from .errors import MediaError, _media_error
from .playback_audio import (
    AudioDecodeCancelled,
    DecodedAudioSegment,
    PyAVAudioDecodeRequest,
    decode_audio_with_pyav,
)

__all__ = ()

#: Identity of the transcription policy: decode reuse, quantisation and the
#: clamping rules below. A different policy must be a new token, so a frozen
#: transcript can always say which rules produced it.
SPEECH_TRANSCRIPTION_POLICY = "movix.media.speech-transcription.v1"

#: Bounded source range of one transcription. A speech recogniser needs the whole
#: take as one signal (context across sentences), so the range is held in memory
#: once: 30 minutes of 16 kHz mono float32 is 115 MB, which is the documented
#: ceiling. A longer take is a typed refusal, never a silent partial transcript.
MAX_TRANSCRIPTION_SOURCE = Time.seconds(1_800)

#: Decode granularity. One chunk is the largest intermediate decode result.
TRANSCRIPTION_CHUNK = Time.seconds(30)

#: Recogniser timestamps are reported on a 20 ms grid in ``faster-whisper``, so
#: they are quantised to that grid instead of pretending to millisecond accuracy.
TIMESTAMP_GRID_TICKS = 50

#: Cue-count bound, shared with the transcript reader's budget.
MAX_TRANSCRIPTION_CUES = 400

#: Priming text of the recogniser, part of the policy above.
#:
#: Whisper's Chinese output defaults to Traditional characters, which is unusable
#: for a Simplified-Chinese product: the same take came back as ``說話``/``壓縮``
#: with no prompt and as ``说话``/``压缩`` with this one. The prompt only primes
#: the first window; measured on this machine it does not change what language
#: auto-detection reports (English audio still detected as ``en`` at 0.999) and
#: does not change the wording of non-Chinese output.
SPEECH_TRANSCRIPTION_PROMPT = "以下是普通话的句子，请使用简体中文。"


class SpeechTranscriptionErrorCode(str, Enum):
    """Closed failure vocabulary of local transcription."""

    DEPENDENCY_MISSING = "speech_transcription_dependency_missing"
    MODEL_MISSING = "speech_transcription_model_missing"
    MODEL_UNREADABLE = "speech_transcription_model_unreadable"
    SOURCE_TOO_LONG = "speech_transcription_source_too_long"
    TOO_MANY_CUES = "speech_transcription_too_many_cues"
    NO_SPEECH = "speech_transcription_no_speech"
    FAILED = "speech_transcription_failed"


class SpeechTranscriptionStage(str, Enum):
    """The three stages a running transcription reports."""

    LOADING_MODEL = "loading_model"
    DECODING_AUDIO = "decoding_audio"
    RECOGNIZING_SPEECH = "recognizing_speech"


@dataclass(frozen=True, slots=True)
class SpeechRecognizerSegment:
    """One line a recogniser reported, in seconds relative to the signal start."""

    start_seconds: float
    end_seconds: float
    text: str

    def __post_init__(self) -> None:
        for name in ("start_seconds", "end_seconds"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(
                value, (int, float)
            ):
                raise TypeError(f"{name} must be a number")
        if not isinstance(self.text, str):
            raise TypeError("text must be a string")


@dataclass(frozen=True, slots=True)
class SpeechRecognizerOutput:
    """One recogniser answer: its language and its ordered raw lines."""

    language: str
    language_probability: float
    segments: tuple[SpeechRecognizerSegment, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.language, str):
            raise TypeError("language must be a string")
        probability = self.language_probability
        if isinstance(probability, bool) or not isinstance(
            probability, (int, float)
        ):
            raise TypeError("language_probability must be a number")
        if not 0.0 <= float(probability) <= 1.0:
            raise ValueError("language_probability must be within [0, 1]")
        if not isinstance(self.segments, tuple):
            raise TypeError("segments must be a tuple")
        if any(
            not isinstance(segment, SpeechRecognizerSegment)
            for segment in self.segments
        ):
            raise TypeError("segments must contain SpeechRecognizerSegment values")


class SpeechRecognizerPort(Protocol):
    """The one inference seam of local transcription.

    A real implementation loads ``faster-whisper`` from ``model_directory`` and
    reads the float32 mono signal. A test implementation returns scripted lines
    without any model. Both are wrapped by the same decode, quantisation,
    clamping and ordering rules, so the seam cannot change the product's time
    semantics.
    """

    def __call__(
        self,
        pcm: bytes,
        sample_rate: int,
        model_directory: Path,
        *,
        cancelled: Callable[[], bool],
    ) -> SpeechRecognizerOutput:  # pragma: no cover - structural
        ...


@dataclass(frozen=True, slots=True)
class SpeechTranscription:
    """The timed transcript lines of one analyzed source range.

    ``cues`` are already ordered, non-overlapping and inside ``analyzed_range``;
    ``language`` and its probability are what the recogniser detected, recorded
    so the review can state which language it claimed to hear.
    """

    cues: tuple[tuple[TimeRange, str], ...]
    analyzed_range: TimeRange
    model_id: str
    language: str
    language_probability: float
    policy: str = SPEECH_TRANSCRIPTION_POLICY

    def __post_init__(self) -> None:
        if not isinstance(self.analyzed_range, TimeRange):
            raise TypeError("analyzed_range must be a TimeRange")
        if not self.cues:
            raise ValueError("a transcription always has transcript lines")
        previous_end: Time | None = None
        for cue in self.cues:
            if not isinstance(cue, tuple) or len(cue) != 2:
                raise TypeError("each cue must be a (TimeRange, str) pair")
            source_range, text = cue
            if not isinstance(source_range, TimeRange):
                raise TypeError("cue ranges must be TimeRange values")
            if not isinstance(text, str) or not text:
                raise TypeError("cue text must be a non-empty string")
            if (
                source_range.start < self.analyzed_range.start
                or source_range.end > self.analyzed_range.end
            ):
                raise ValueError("a cue lies outside the analyzed range")
            if previous_end is not None and source_range.start < previous_end:
                raise ValueError("transcript cues must not overlap")
            previous_end = source_range.end
        for name in ("model_id", "language", "policy"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        probability = self.language_probability
        if isinstance(probability, bool) or not isinstance(
            probability, (int, float)
        ):
            raise TypeError("language_probability must be a number")
        if not 0.0 <= float(probability) <= 1.0:
            raise ValueError("language_probability must be within [0, 1]")

    @property
    def cue_count(self) -> int:
        return len(self.cues)

    @property
    def covered_duration(self) -> Time:
        total = Time.zero()
        for source_range, _text in self.cues:
            total += source_range.duration
        return total


def transcribe_speech(
    request: SpeechAnalysisRequest,
    *,
    model_id: str,
    model_directory: Path,
    recognizer: SpeechRecognizerPort | None = None,
    on_stage: Callable[[SpeechTranscriptionStage], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> SpeechTranscription:
    """Transcribe one resolved source audio range on this machine.

    Decoding, quantisation, clamping and ordering are shared by every caller;
    only :data:`SpeechRecognizerPort` differs between the real recogniser and a
    test double. A cancelled decode or a cancelled recognition raises
    :class:`~movix.media.AudioDecodeCancelled`; a take with no recognizable
    speech raises the typed ``speech_transcription_no_speech`` instead of
    returning an empty transcript.
    """

    if not isinstance(request, SpeechAnalysisRequest):
        raise TypeError("request must be a SpeechAnalysisRequest")
    if not isinstance(model_id, str) or not model_id:
        raise TypeError("model_id must be a non-empty string")
    if on_stage is not None and not callable(on_stage):
        raise TypeError("on_stage must be callable or None")
    if cancelled is not None and not callable(cancelled):
        raise TypeError("cancelled must be callable or None")
    if recognizer is not None and not callable(recognizer):
        raise TypeError("recognizer must be callable or None")
    stop = cancelled if cancelled is not None else _never_cancelled
    if request.source_range.duration > MAX_TRANSCRIPTION_SOURCE:
        raise _media_error(
            SpeechTranscriptionErrorCode.SOURCE_TOO_LONG.value,
            "This take is longer than the bounded local transcription range",
            details={
                "seconds": _seconds_text(request.source_range.duration),
                "limit": _seconds_text(MAX_TRANSCRIPTION_SOURCE),
            },
        )
    if on_stage is not None:
        on_stage(SpeechTranscriptionStage.DECODING_AUDIO)
    pcm = _decode_source_audio(request, stop)
    if stop():
        raise AudioDecodeCancelled()
    if on_stage is not None:
        on_stage(SpeechTranscriptionStage.LOADING_MODEL)
    if not isinstance(model_directory, Path):
        model_directory = Path(model_directory)
    if not model_directory.is_dir():
        raise _media_error(
            SpeechTranscriptionErrorCode.MODEL_MISSING.value,
            "The speech model is not installed on this machine",
            details={"model_id": model_id},
        )
    backend = recognizer if recognizer is not None else _faster_whisper_recognizer
    if on_stage is not None:
        on_stage(SpeechTranscriptionStage.RECOGNIZING_SPEECH)
    output = backend(
        pcm,
        request.output_spec.sample_rate,
        model_directory,
        cancelled=stop,
    )
    if not isinstance(output, SpeechRecognizerOutput):
        raise _media_error(
            SpeechTranscriptionErrorCode.FAILED.value,
            "The speech recogniser returned an unexpected result",
        )
    cues = _ordered_cues(output.segments, request.source_range)
    if not cues:
        raise _media_error(
            SpeechTranscriptionErrorCode.NO_SPEECH.value,
            "No usable speech was recognized in this take",
        )
    if len(cues) > MAX_TRANSCRIPTION_CUES:
        raise _media_error(
            SpeechTranscriptionErrorCode.TOO_MANY_CUES.value,
            "The recognized transcript has more lines than the cut can carry",
            details={"cues": len(cues), "limit": MAX_TRANSCRIPTION_CUES},
        )
    return SpeechTranscription(
        cues=cues,
        analyzed_range=request.source_range,
        model_id=model_id,
        language=output.language,
        language_probability=float(output.language_probability),
    )


def _decode_source_audio(
    request: SpeechAnalysisRequest,
    stop: Callable[[], bool],
) -> bytes:
    """Decode the whole analyzed range to one 16 kHz mono float32 signal.

    The same chunked decode the pause analysis uses, accumulated because a
    recogniser needs the take as one signal. Channels are averaged to mono by
    the output spec, so the caller keeps the single shared decoder and its
    sample-exact source mapping.
    """

    mixer = load_native_module().NativeAudioMixer()
    chunks: list[bytes] = []
    try:
        offset = Time.zero()
        total = request.source_range.duration
        while offset < total:
            if stop():
                raise AudioDecodeCancelled()
            remaining = total - offset
            duration = (
                TRANSCRIPTION_CHUNK if remaining > TRANSCRIPTION_CHUNK
                else remaining
            )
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
                    output_spec=SPEECH_OUTPUT_SPEC,
                    block_target=Time.seconds(1),
                ),
                cancelled=stop,
                mixer=mixer,
            )
            chunks.append(_mono_float32(decoded, SPEECH_OUTPUT_SPEC.channel_count))
            offset += duration
    finally:
        mixer.close()
    return b"".join(chunks)


def _mono_float32(decoded: DecodedAudioSegment, channels: int) -> bytes:
    """Flatten one decoded window to a plain mono float32 signal."""

    if channels <= 1:
        return b"".join(block.payload for block in decoded.blocks)
    samples = array("f")
    for block in decoded.blocks:
        samples.frombytes(block.payload)
    if len(samples) % channels:
        raise _media_error(
            "speech_transcription_pcm_shape",
            "Decoded PCM is not a whole number of output frames",
        )
    mono = array("f", bytes(4 * (len(samples) // channels)))
    for index in range(len(mono)):
        base = index * channels
        total = 0.0
        for channel in range(channels):
            total += samples[base + channel]
        mono[index] = total / channels
    return mono.tobytes()


def _ordered_cues(
    segments: tuple[SpeechRecognizerSegment, ...],
    analyzed_range: TimeRange,
) -> tuple[tuple[TimeRange, str], ...]:
    """Clamp, quantise and order recogniser lines into legal transcript cues."""

    cues: list[tuple[TimeRange, str]] = []
    previous_end = analyzed_range.start
    for segment in segments:
        text = " ".join(segment.text.split())
        if not text:
            continue
        # A recogniser reports instants relative to the signal it was given, and
        # that signal starts where the analyzed source range starts. A take whose
        # analysis begins at 2 s therefore reports its first line at 2 s, not at
        # 0 s - the audio stream's own offset is already inside the range.
        start = _quantise(
            analyzed_range.start + _grid(segment.start_seconds),
            analyzed_range,
        )
        end = _quantise(
            analyzed_range.start + _grid(segment.end_seconds),
            analyzed_range,
        )
        if start < previous_end:
            start = previous_end
        if end <= start:
            continue
        if start >= analyzed_range.end:
            break
        cues.append((TimeRange.from_start_end(start, end), text))
        previous_end = end
    return tuple(cues)


def _grid(seconds: float) -> Time:
    """One relative instant on the recogniser's 20 ms grid."""

    ticks = int(
        (Decimal(repr(float(seconds))) * TIMESTAMP_GRID_TICKS).quantize(
            Decimal(1),
            rounding=ROUND_HALF_UP,
        )
    )
    return Time(ticks, TIMESTAMP_GRID_TICKS)


def _quantise(instant: Time, analyzed_range: TimeRange) -> Time:
    """Clamp one absolute instant into the analyzed take."""

    if instant < analyzed_range.start:
        return analyzed_range.start
    if instant > analyzed_range.end:
        return analyzed_range.end
    return instant


def _seconds_text(time: Time) -> str:
    fraction = time.to_fraction()
    if fraction.denominator == 1:
        return str(fraction.numerator)
    return f"{fraction.numerator}/{fraction.denominator}"


def _never_cancelled() -> bool:
    return False


def _faster_whisper_recognizer(
    pcm: bytes,
    sample_rate: int,
    model_directory: Path,
    *,
    cancelled: Callable[[], bool],
) -> SpeechRecognizerOutput:
    """The production recogniser: ``faster-whisper`` on CPU ``int8``.

    Imported here, not at module import time, so a build without the optional
    dependency fails with one typed code instead of an ImportError at startup.
    ``local_files_only`` guarantees the model comes from the published local
    directory: a missing file is an error, never an online fetch.
    """

    try:
        from faster_whisper import WhisperModel
    except ImportError as error:
        raise _media_error(
            SpeechTranscriptionErrorCode.DEPENDENCY_MISSING.value,
            "Local transcription needs the optional speech dependency",
            details={"reason": type(error).__name__},
        ) from error
    try:
        import numpy
    except ImportError as error:  # pragma: no cover - numpy ships with it
        raise _media_error(
            SpeechTranscriptionErrorCode.DEPENDENCY_MISSING.value,
            "Local transcription needs the optional speech dependency",
            details={"reason": type(error).__name__},
        ) from error
    try:
        model = WhisperModel(
            str(model_directory),
            device="cpu",
            compute_type="int8",
            local_files_only=True,
            num_workers=1,
        )
    except Exception as error:  # noqa: BLE001 - the runtime raises its own types
        raise _media_error(
            SpeechTranscriptionErrorCode.MODEL_UNREADABLE.value,
            "The installed speech model could not be loaded",
            details={"reason": type(error).__name__},
        ) from error
    signal = numpy.frombuffer(pcm, dtype=numpy.float32)
    try:
        segments, info = model.transcribe(
            signal,
            language=None,
            task="transcribe",
            beam_size=5,
            vad_filter=False,
            condition_on_previous_text=True,
            initial_prompt=SPEECH_TRANSCRIPTION_PROMPT,
        )
        collected: list[SpeechRecognizerSegment] = []
        for segment in segments:
            if cancelled():
                raise AudioDecodeCancelled()
            collected.append(
                SpeechRecognizerSegment(
                    start_seconds=float(segment.start),
                    end_seconds=float(segment.end),
                    text=str(segment.text),
                )
            )
    except AudioDecodeCancelled:
        raise
    except MediaError:
        raise
    except Exception as error:  # noqa: BLE001 - the runtime raises its own types
        raise _media_error(
            SpeechTranscriptionErrorCode.FAILED.value,
            "The speech recogniser failed on this take",
            details={"reason": type(error).__name__},
        ) from error
    return SpeechRecognizerOutput(
        language=str(getattr(info, "language", "") or "und"),
        language_probability=float(
            getattr(info, "language_probability", 0.0) or 0.0
        ),
        segments=tuple(collected),
    )
