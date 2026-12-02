"""Private Assistant voice-over evidence: transcript, pauses and cut windows.

Owner: ``movix.app``. This module turns two local, read-only inputs into one
frozen evidence value the Assistant's edit task can quote to a provider and
then validate an answer against:

* a **timed transcript** the user explicitly chose (an SRT sidecar of the take),
  read as text only: no audio, no picture and no path leaves the device
  for it;
* the **speech/pause spans** measured locally by
  :mod:`movix.media._speech_evidence` from the take's own confirmed audio
  stream, through the one shared Audio Stream execution.

It owns no widget, no thread, no request and no Project write. It never mints a
candidate: it only decides which source windows a cut may legally start and end
on, and it records every adjustment instead of silently moving a boundary.

Two rules make a talking-head cut different from a metadata rough cut:

1. a claimed cut boundary must land inside a *measured pause* (or at the very
   edge of the analyzed take); a boundary that falls inside an utterance is not
   silently accepted, because that is exactly the "cut mid-sentence" defect the
   evidence exists to prevent;
2. a boundary the model placed within :data:`CUT_SNAP_TOLERANCE` of a pause is
   moved into that pause, on the edit-rate frame grid, and the movement is
   recorded as a reviewable adjustment rather than hidden.

Everything here is session-scoped evidence: it never enters the Project, its
history, dirty state or revision, and it is discarded when the task ends.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from hashlib import sha256
from pathlib import Path

from movix.core import (
    Asset,
    AudioStream,
    FrameRate,
    Project,
    Time,
    TimeRange,
    VideoStream,
)
from movix.media import MediaError, local_media_path
from movix.media import AudioDecodeCancelled
from movix.media._speech_evidence import (
    SPEECH_EVIDENCE_POLICY,
    SpeechAnalysisRequest,
    SpeechEvidenceAnalysis,
    analyze_speech_evidence,
)

from .caption_import import _read_srt_cue_timecodes

__all__ = ()

#: Identity of the evidence payload a voice-over cut request carries.
VOICEOVER_EVIDENCE_SCHEMA = "movix.ai.voiceover-evidence.v1"

#: Local policy revision of the assembly/alignment rules in this module.
VOICEOVER_EVIDENCE_REVISION = 1

#: Bounded transcript size. A three-minute take has a few dozen cues; the bound
#: exists so a wrong file cannot freeze the UI or blow the request budget.
MAX_TRANSCRIPT_CUES = 400
MAX_TRANSCRIPT_BYTES = 262_144
MAX_CUE_CHARACTERS = 300
MAX_EVIDENCE_CHARACTERS = 60_000

#: How far a claimed boundary may be moved into a measured pause. Beyond this
#: the answer is refused: moving it further would be guessing which sentence the
#: model meant.
CUT_SNAP_TOLERANCE = Time(3, 10)

#: A pause shorter than this cannot host a frame-aligned cut at 25 fps and is
#: therefore not offered as a cut window.
MIN_CUT_PAUSE = Time(1, 25)


class AiVoiceoverErrorCode(str, Enum):
    """Closed failure vocabulary of the local voice-over evidence step."""

    TRANSCRIPT_UNREADABLE = "ai_voiceover_transcript_unreadable"
    TRANSCRIPT_EMPTY = "ai_voiceover_transcript_empty"
    TRANSCRIPT_TOO_LARGE = "ai_voiceover_transcript_too_large"
    TRANSCRIPT_CUE_INVALID = "ai_voiceover_transcript_cue_invalid"
    TRANSCRIPT_OUT_OF_MEDIA = "ai_voiceover_transcript_out_of_media"
    TRANSCRIPT_OVERLAP = "ai_voiceover_transcript_overlap"
    TRANSCRIPT_MISMATCH = "ai_voiceover_transcript_mismatch"
    NO_VIDEO_STREAM = "ai_voiceover_no_video_stream"
    NO_AUDIO_STREAM = "ai_voiceover_no_audio_stream"
    NO_SPEECH = "ai_voiceover_no_speech"
    MEDIA_UNREADABLE = "ai_voiceover_media_unreadable"
    EVIDENCE_TOO_LARGE = "ai_voiceover_evidence_too_large"
    CUT_OUT_OF_RANGE = "ai_voiceover_cut_out_of_range"
    CUT_NOT_ON_PAUSE = "ai_voiceover_cut_not_on_pause"


class AiVoiceoverError(Exception):
    """One typed refusal of the local evidence step or of a cut boundary."""

    def __init__(
        self,
        code: AiVoiceoverErrorCode,
        *,
        cue_index: int | None = None,
        details: str | None = None,
    ) -> None:
        super().__init__(details or code.value)
        if not isinstance(code, AiVoiceoverErrorCode):
            raise TypeError("code must be an AiVoiceoverErrorCode")
        self.code = code
        self.cue_index = cue_index
        self.details = details


class AiTranscriptSource(str, Enum):
    """Where the timed transcript lines the cut reasons about came from.

    Both sources end in the same evidence assembly, the same pause measurement
    and the same cut validation; only the origin of the wording differs. The
    distinction exists because the review, the provider payload and the frozen
    evidence must all say honestly whether the text was written by a human or
    recognized on this machine.
    """

    SRT_FILE = "srt_file"
    LOCAL_ASR = "local_asr"


@dataclass(frozen=True, slots=True)
class AiTranscriptSelection:
    """One transcript the user explicitly chose for this task.

    For :attr:`AiTranscriptSource.SRT_FILE` only the display name and the local
    path are stored here; the file itself is read after the user confirms, so
    changing it on disk between the review and the confirmed step cannot
    silently swap the transcript that was disclosed. The path never leaves the
    device.

    For :attr:`AiTranscriptSource.LOCAL_ASR` there is no file at all: the
    selection names the pinned model that will run on this machine, and any
    ``path``/``name`` is rejected so a later step cannot read a file the review
    never disclosed.
    """

    source: AiTranscriptSource
    path: str = ""
    name: str = ""
    model_id: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.source, AiTranscriptSource):
            raise TypeError("source must be an AiTranscriptSource")
        for field in ("path", "name", "model_id"):
            value = getattr(self, field)
            if not isinstance(value, str):
                raise TypeError(f"{field} must be a string")
        if self.source is AiTranscriptSource.SRT_FILE:
            if not self.path or not self.name:
                raise TypeError(
                    "an SRT selection needs a path and a display name"
                )
            if self.model_id:
                raise ValueError("an SRT selection runs no model")
            return
        if not self.model_id:
            raise TypeError("a local transcription selection needs a model_id")
        if self.path or self.name:
            raise ValueError(
                "a local transcription selection has no file or file name"
            )


def srt_transcript_selection(path: str) -> AiTranscriptSelection:
    """Build the SRT selection of one local file, with its display name."""

    if not isinstance(path, str) or not path:
        raise TypeError("path must be a non-empty string")
    return AiTranscriptSelection(
        source=AiTranscriptSource.SRT_FILE,
        path=path,
        name=Path(path).name or path,
    )


def local_asr_selection(model_id: str) -> AiTranscriptSelection:
    """Build the on-device transcription selection of one pinned model."""

    if not isinstance(model_id, str) or not model_id:
        raise TypeError("model_id must be a non-empty string")
    return AiTranscriptSelection(
        source=AiTranscriptSource.LOCAL_ASR,
        model_id=model_id,
    )


@dataclass(frozen=True, slots=True)
class AiTranscriptInput:
    """Read transcript lines plus the honest provenance of their wording.

    ``label`` is a display-only value: the SRT file's own name, or the model's
    catalogue name for local transcription. It is shown in the local review and
    in the task summary, and it is never part of what the provider receives.
    """

    source: AiTranscriptSource
    label: str
    cues: tuple[tuple[TimeRange, str], ...]
    digest: str
    language: str | None = None
    language_probability: float | None = None
    model_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source, AiTranscriptSource):
            raise TypeError("source must be an AiTranscriptSource")
        for name in ("label", "digest"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        if not isinstance(self.cues, tuple) or not self.cues:
            raise ValueError("a transcript input always has timed lines")
        if len(self.cues) > MAX_TRANSCRIPT_CUES:
            raise ValueError("a transcript input carries too many lines")
        for cue in self.cues:
            if not isinstance(cue, tuple) or len(cue) != 2:
                raise TypeError("each cue must be a (TimeRange, str) pair")
            source_range, text = cue
            if not isinstance(source_range, TimeRange):
                raise TypeError("cue ranges must be TimeRange values")
            if not isinstance(text, str) or not text:
                raise TypeError("cue text must be a non-empty string")
        if self.source is AiTranscriptSource.LOCAL_ASR:
            if not self.model_id:
                raise ValueError(
                    "a local transcription input names the model it came from"
                )
        elif self.model_id is not None or self.language is not None:
            raise ValueError(
                "a user-supplied transcript has no model or detected language"
            )
        if self.language is not None and (
            not isinstance(self.language, str) or not self.language
        ):
            raise TypeError("language must be a non-empty string or None")
        probability = self.language_probability
        if probability is not None:
            if isinstance(probability, bool) or not isinstance(
                probability, (int, float)
            ):
                raise TypeError("language_probability must be a number or None")
            if not 0.0 <= float(probability) <= 1.0:
                raise ValueError(
                    "language_probability must be within [0, 1]"
                )

    @property
    def is_local_transcription(self) -> bool:
        return self.source is AiTranscriptSource.LOCAL_ASR



@dataclass(frozen=True, slots=True)
class AiVoiceoverAsset:
    """The one authorized take a voice-over cut may read.

    Both Stream identities are committed Core facts: the video Stream is what
    the resulting Clips will place, the audio Stream is what the pause evidence
    is measured from. They are resolved once, here, so no step of the task can
    quietly analyze a different stream than the one the review named.
    """

    asset_id: str
    display_name: str
    video_stream_id: str
    audio_stream_id: str
    duration: Time
    analysis_request: SpeechAnalysisRequest

    def __post_init__(self) -> None:
        for name in ("asset_id", "display_name", "video_stream_id",
                     "audio_stream_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        if not isinstance(self.duration, Time) or self.duration <= Time.zero():
            raise TypeError("duration must be a positive Time")
        if not isinstance(self.analysis_request, SpeechAnalysisRequest):
            raise TypeError(
                "analysis_request must be a SpeechAnalysisRequest"
            )


@dataclass(frozen=True, slots=True)
class AiTranscriptCue:
    """One transcript line, with the basis of each of its two boundaries.

    ``start_basis``/``end_basis`` are closed tokens, not prose: ``pause`` when
    the boundary already sits in a measured pause, ``adjusted`` when it was
    moved into one, and ``utterance`` when the text timing disagrees with the
    measured audio and no pause was close enough to claim.
    """

    index: int
    source_range: TimeRange
    text: str
    start_basis: str
    end_basis: str

    def __post_init__(self) -> None:
        if isinstance(self.index, bool) or not isinstance(self.index, int):
            raise TypeError("index must be an int")
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if not isinstance(self.text, str) or not self.text:
            raise TypeError("text must be a non-empty string")
        for name in ("start_basis", "end_basis"):
            if getattr(self, name) not in _BASIS_TOKENS:
                raise TypeError(f"{name} must be one of {_BASIS_TOKENS}")


_BASIS_TOKENS = frozenset({"pause", "adjusted", "utterance", "media_edge"})


@dataclass(frozen=True, slots=True)
class AiSpeechEvidence:
    """The frozen local evidence a voice-over cut is judged against."""

    asset: AiVoiceoverAsset
    cues: tuple[AiTranscriptCue, ...]
    analysis: SpeechEvidenceAnalysis
    transcript: AiTranscriptInput
    schema: str = VOICEOVER_EVIDENCE_SCHEMA
    revision: int = VOICEOVER_EVIDENCE_REVISION

    def __post_init__(self) -> None:
        if not isinstance(self.asset, AiVoiceoverAsset):
            raise TypeError("asset must be an AiVoiceoverAsset")
        if not self.cues:
            raise ValueError("voice-over evidence always has Transcript cues")
        if any(not isinstance(cue, AiTranscriptCue) for cue in self.cues):
            raise TypeError("cues must be AiTranscriptCue values")
        if not isinstance(self.analysis, SpeechEvidenceAnalysis):
            raise TypeError("analysis must be a SpeechEvidenceAnalysis")
        if not isinstance(self.transcript, AiTranscriptInput):
            raise TypeError("transcript must be an AiTranscriptInput")
        if not self.analysis.has_speech:
            raise ValueError("voice-over evidence needs measured speech")

    @property
    def transcript_name(self) -> str:
        """Display-only label of the transcript: a file name or a model name."""

        return self.transcript.label

    @property
    def transcript_digest(self) -> str:
        return self.transcript.digest

    @property
    def transcript_source(self) -> AiTranscriptSource:
        return self.transcript.source


    @property
    def cue_count(self) -> int:
        return len(self.cues)

    @property
    def pause_count(self) -> int:
        return len(self.analysis.pauses)

    @property
    def covered_duration(self) -> Time:
        """How much of the take the transcript actually times.

        The gap between the sum of the cue durations and the analyzed duration
        is the honest coverage limit the review and the prompt both state.
        """

        total = Time.zero()
        for cue in self.cues:
            total += cue.source_range.duration
        return total

    @property
    def adjusted_cue_count(self) -> int:
        return sum(
            1
            for cue in self.cues
            if "adjusted" in (cue.start_basis, cue.end_basis)
        )


def resolve_voiceover_asset(
    project: Project,
    asset_id: str,
) -> AiVoiceoverAsset:
    """Resolve the one take a voice-over cut may read, or refuse in words.

    A take must have exactly one confirmed video Stream (the cut places video)
    and at least one confirmed Audio Stream with a saved binding, an approved
    sample rate and a known duration (the pause evidence decodes it). Anything
    else is a typed refusal instead of a half-analyzed request.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(asset_id, str) or not asset_id:
        raise TypeError("asset_id must be a non-empty string")
    asset = next(
        (value for value in project.assets if value.id == asset_id),
        None,
    )
    if asset is None:
        raise AiVoiceoverError(
            AiVoiceoverErrorCode.NO_AUDIO_STREAM,
            details="the authorized Asset is not part of this Project",
        )
    video = _confirmed_video_stream(asset)
    if video is None:
        raise AiVoiceoverError(AiVoiceoverErrorCode.NO_VIDEO_STREAM)
    audio = _primary_audio_stream(asset)
    if audio is None:
        raise AiVoiceoverError(AiVoiceoverErrorCode.NO_AUDIO_STREAM)
    assert audio.duration is not None
    assert audio.sample_rate is not None
    assert audio.binding is not None
    try:
        media_path = local_media_path(asset.semantic_media_target)
    except MediaError as error:
        raise AiVoiceoverError(
            AiVoiceoverErrorCode.MEDIA_UNREADABLE,
            details=str(error.code),
        ) from error
    analyzed = TimeRange(Time.zero(), audio.duration)
    return AiVoiceoverAsset(
        asset_id=asset.id,
        display_name=asset.user_metadata.display_name_for(asset.name),
        video_stream_id=video.id,
        audio_stream_id=audio.id,
        duration=audio.duration,
        analysis_request=SpeechAnalysisRequest(
            media_path=media_path,
            binding=audio.binding,
            physical_first_presentation_time=audio.presentation_offset,
            source_sample_rate=audio.sample_rate,
            source_range=analyzed,
        ),
    )


def _confirmed_video_stream(asset: Asset) -> VideoStream | None:
    confirmed = set(asset.confirmed_stream_ids)
    for stream in asset.streams:
        if isinstance(stream, VideoStream) and stream.id in confirmed:
            return stream
    return None


def _primary_audio_stream(asset: Asset) -> AudioStream | None:
    confirmed = set(asset.confirmed_stream_ids)
    for stream in asset.streams:
        if not isinstance(stream, AudioStream) or stream.id not in confirmed:
            continue
        if (
            stream.duration is not None
            and stream.sample_rate is not None
            and stream.binding is not None
        ):
            return stream
    return None


def read_transcript_cues(
    text: str,
    *,
    media_duration: Time,
) -> tuple[tuple[TimeRange, str], ...]:
    """Read one SRT transcript into ordered, in-media, non-overlapping cues.

    The parser is the Caption owner's (``movix.app.caption_import``); this
    function only adds the rules a *cut* needs: every cue must be timed, must
    lie inside the take, must be in order and must not overlap the previous one.
    A malformed file is a typed refusal, never a silently shorter transcript.
    """

    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if not text.strip():
        raise AiVoiceoverError(AiVoiceoverErrorCode.TRANSCRIPT_EMPTY)
    blocks = _read_srt_cue_timecodes(text)
    if not blocks:
        raise AiVoiceoverError(AiVoiceoverErrorCode.TRANSCRIPT_EMPTY)
    if len(blocks) > MAX_TRANSCRIPT_CUES:
        raise AiVoiceoverError(AiVoiceoverErrorCode.TRANSCRIPT_TOO_LARGE)
    cues: list[tuple[TimeRange, str]] = []
    previous_end: Time | None = None
    for block in blocks:
        if block.start_ms is None or block.end_ms is None:
            raise AiVoiceoverError(
                AiVoiceoverErrorCode.TRANSCRIPT_CUE_INVALID,
                cue_index=block.index,
                details="the cue has no readable timecode",
            )
        body = " ".join(
            line.strip() for line in block.text.splitlines() if line.strip()
        )
        if not body:
            raise AiVoiceoverError(
                AiVoiceoverErrorCode.TRANSCRIPT_CUE_INVALID,
                cue_index=block.index,
                details="the cue has no text",
            )
        if len(body) > MAX_CUE_CHARACTERS:
            raise AiVoiceoverError(
                AiVoiceoverErrorCode.TRANSCRIPT_TOO_LARGE,
                cue_index=block.index,
            )
        start = Time(block.start_ms, 1_000)
        end = Time(block.end_ms, 1_000)
        if end <= start:
            raise AiVoiceoverError(
                AiVoiceoverErrorCode.TRANSCRIPT_CUE_INVALID,
                cue_index=block.index,
                details="the cue range is empty or reversed",
            )
        if end > media_duration:
            raise AiVoiceoverError(
                AiVoiceoverErrorCode.TRANSCRIPT_OUT_OF_MEDIA,
                cue_index=block.index,
            )
        if previous_end is not None and start < previous_end:
            raise AiVoiceoverError(
                AiVoiceoverErrorCode.TRANSCRIPT_OVERLAP,
                cue_index=block.index,
            )
        previous_end = end
        cues.append((TimeRange.from_start_end(start, end), body))
    return tuple(cues)


def read_transcript_input(
    selection: AiTranscriptSelection,
    *,
    media_duration: Time,
) -> AiTranscriptInput:
    """Read one user-chosen SRT file into the shared transcript input.

    Only a local file selection is accepted here: an on-device transcription has
    no file to read, and passing its selection must not quietly fall back to a
    path. The digest is over the exact bytes decoded as text, so re-reading the
    same file yields the same provenance.
    """

    if not isinstance(selection, AiTranscriptSelection):
        raise TypeError("selection must be an AiTranscriptSelection")
    if selection.source is not AiTranscriptSource.SRT_FILE:
        raise ValueError("only an SRT selection can be read from a file")
    if not isinstance(media_duration, Time):
        raise TypeError("media_duration must be a Time")
    name, text = transcript_file_text(Path(selection.path))
    return AiTranscriptInput(
        source=AiTranscriptSource.SRT_FILE,
        label=name,
        cues=read_transcript_cues(text, media_duration=media_duration),
        digest=sha256(text.encode("utf-8")).hexdigest(),
    )


def build_speech_evidence(
    asset: AiVoiceoverAsset,
    *,
    transcript: AiTranscriptInput,
    edit_rate: FrameRate,
    cancelled: object = None,
) -> AiSpeechEvidence:
    """Measure the take and align the transcript to the measured pauses.

    The measurement is the authority of *where* a cut may land; the transcript
    only explains what the take says and where a sentence starts. A cue boundary
    is reported with the basis it really has, so a transcript whose times drift
    from the audio is visible instead of silently trusted.

    Both transcript sources (a user's SRT file and an on-device transcription)
    arrive here as the same :class:`AiTranscriptInput`, so there is exactly one
    pause measurement, one alignment rule and one evidence budget.
    """

    if not isinstance(asset, AiVoiceoverAsset):
        raise TypeError("asset must be an AiVoiceoverAsset")
    if not isinstance(transcript, AiTranscriptInput):
        raise TypeError("transcript must be an AiTranscriptInput")
    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")
    cues = _bounded_input_cues(transcript.cues, asset.duration)
    try:
        analysis = analyze_speech_evidence(
            asset.analysis_request,
            cancelled=cancelled if callable(cancelled) else None,
        )
    except MediaError as error:
        raise AiVoiceoverError(
            AiVoiceoverErrorCode.MEDIA_UNREADABLE,
            details=str(error.code),
        ) from error
    if not analysis.has_speech:
        raise AiVoiceoverError(AiVoiceoverErrorCode.NO_SPEECH)
    aligned = tuple(
        _align_cue(index, source_range, text, analysis, edit_rate)
        for index, (source_range, text) in enumerate(cues, start=1)
    )
    return AiSpeechEvidence(
        asset=asset,
        cues=aligned,
        analysis=analysis,
        transcript=transcript,
    )


def _bounded_input_cues(
    cues: tuple[tuple[TimeRange, str], ...],
    media_duration: Time,
) -> tuple[tuple[TimeRange, str], ...]:
    """Re-check every transcript line against the take it describes.

    A locally recognized transcript already went through the recogniser's own
    clamping, but the take it was recognized from is a committed media fact and
    a loaded value could still disagree with it. The same ordered, in-media,
    non-overlapping rules the SRT reader applies therefore run once more here,
    so neither source can produce a cue the cut evidence does not accept.
    """

    if any(
        source_range.end > media_duration for source_range, _text in cues
    ):
        raise AiVoiceoverError(AiVoiceoverErrorCode.TRANSCRIPT_OUT_OF_MEDIA)
    previous_end: Time | None = None
    for source_range, _text in cues:
        if source_range.duration <= Time.zero():
            raise AiVoiceoverError(
                AiVoiceoverErrorCode.TRANSCRIPT_CUE_INVALID,
            )
        if previous_end is not None and source_range.start < previous_end:
            raise AiVoiceoverError(AiVoiceoverErrorCode.TRANSCRIPT_OVERLAP)
        previous_end = source_range.end
    return cues


def _align_cue(
    index: int,
    source_range: TimeRange,
    text: str,
    analysis: SpeechEvidenceAnalysis,
    edit_rate: FrameRate,
) -> AiTranscriptCue:
    """Record which measured pause each cue boundary really belongs to."""

    start, start_basis = _align_boundary(
        source_range.start,
        analysis,
        edit_rate,
        is_start=True,
    )
    end, end_basis = _align_boundary(
        source_range.end,
        analysis,
        edit_rate,
        is_start=False,
    )
    if end <= start:
        raise AiVoiceoverError(
            AiVoiceoverErrorCode.TRANSCRIPT_CUE_INVALID,
            cue_index=index,
            details="the cue collapses once aligned to the measured pauses",
        )
    return AiTranscriptCue(
        index=index,
        source_range=TimeRange.from_start_end(start, end),
        text=text,
        start_basis=start_basis,
        end_basis=end_basis,
    )


def _align_boundary(
    time: Time,
    analysis: SpeechEvidenceAnalysis,
    edit_rate: FrameRate,
    *,
    is_start: bool,
) -> tuple[Time, str]:
    """Snap one cue boundary into a measured pause when one is close enough."""

    analyzed = analysis.analyzed_range
    if time == analyzed.start or time == analyzed.end:
        return time, "media_edge"
    pause = _pause_at(analysis, time)
    if pause is not None:
        return frame_inside(time, pause, edit_rate, prefer_start=is_start), (
            "pause"
        )
    nearest = analysis.nearest_pause(time)
    if nearest is not None:
        target = _clamp(time, nearest)
        aligned = frame_inside(
            target, nearest, edit_rate, prefer_start=is_start
        )
        if aligned != time and _movement(time, aligned) <= CUT_SNAP_TOLERANCE:
            return aligned, "adjusted"
    return time, "utterance"


def _pause_at(
    analysis: SpeechEvidenceAnalysis,
    time: Time,
) -> TimeRange | None:
    """The measured pause that contains ``time``, edges included.

    A cue whose timecode already sits exactly on a pause edge is not "drifted":
    it agrees with the measurement, so no adjustment is reported for it.
    """

    for span in analysis.pauses:
        if span.start <= time <= span.end:
            return span
    return None


def _clamp(time: Time, span: TimeRange) -> Time:
    """The instant of ``span`` closest to ``time``."""

    if time < span.start:
        return span.start
    if time > span.end:
        return span.end
    return time


def frame_inside(
    time: Time,
    span: TimeRange,
    edit_rate: FrameRate,
    *,
    prefer_start: bool,
) -> Time:
    """The nearest frame-aligned instant strictly inside ``span``.

    Cutting needs a boundary that lies in the pause *and* on the edit grid. When
    the pause is too short to host one, the requested instant is kept so the
    caller can refuse the cut instead of producing an empty range.
    """

    first = frame_ceil(span.start, edit_rate)
    last = frame_floor(span.end, edit_rate)
    if last <= first:
        return time
    if time <= first:
        return first
    if time >= last:
        return last
    aligned = frame_round(time, edit_rate)
    if aligned <= first:
        return first
    if aligned >= last:
        return last
    return aligned


def frame_floor(time: Time, edit_rate: FrameRate) -> Time:
    """The latest edit-rate frame instant at or before ``time``."""

    frame = time.to_fraction() // edit_rate.frame_duration.to_fraction()
    return Time.frames(int(frame), edit_rate)


def frame_ceil(time: Time, edit_rate: FrameRate) -> Time:
    """The earliest edit-rate frame instant at or after ``time``."""

    duration = edit_rate.frame_duration.to_fraction()
    value = time.to_fraction()
    frame = -((-value) // duration)
    return Time.frames(int(frame), edit_rate)


def frame_round(time: Time, edit_rate: FrameRate) -> Time:
    """The nearest edit-rate frame instant to ``time``."""

    half = edit_rate.frame_duration.to_fraction() / 2
    return frame_floor(time + Time(half.numerator, half.denominator), edit_rate)


def cut_windows(
    analysis: SpeechEvidenceAnalysis,
    edit_rate: FrameRate,
) -> tuple[TimeRange, ...]:
    """Every frame-aligned window inside which a cut may legally land."""

    windows: list[TimeRange] = []
    for pause in analysis.pauses:
        if pause.duration < MIN_CUT_PAUSE:
            continue
        first = frame_ceil(pause.start, edit_rate)
        last = frame_floor(pause.end, edit_rate)
        if last <= first:
            continue
        windows.append(TimeRange.from_start_end(first, last))
    return tuple(windows)


def normalize_source_window(
    requested: TimeRange,
    evidence: AiSpeechEvidence,
    edit_rate: FrameRate,
    *,
    segment_index: int,
) -> tuple[TimeRange, tuple[str, ...]]:
    """Validate one claimed segment window against the measured pauses.

    Returns the window that may be used, plus one human-readable adjustment per
    boundary that had to move. A boundary that is inside an utterance and
    further than :data:`CUT_SNAP_TOLERANCE` from any pause refuses the whole
    segment: that is the "cut middle of a sentence" case this evidence exists to
    catch, and it is never repaired by guessing.
    """

    if not isinstance(requested, TimeRange):
        raise TypeError("requested must be a TimeRange")
    if not isinstance(evidence, AiSpeechEvidence):
        raise TypeError("evidence must be an AiSpeechEvidence")
    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")
    analysis = evidence.analysis
    windows = cut_windows(analysis, edit_rate)
    adjustments: list[str] = []
    start = _normalize_boundary(
        requested.start,
        analysis,
        windows,
        edit_rate,
        segment_index=segment_index,
        is_start=True,
        adjustments=adjustments,
    )
    end = _normalize_boundary(
        requested.end,
        analysis,
        windows,
        edit_rate,
        segment_index=segment_index,
        is_start=False,
        adjustments=adjustments,
    )
    if end <= start:
        raise AiVoiceoverError(
            AiVoiceoverErrorCode.CUT_OUT_OF_RANGE,
            details=f"segment {segment_index} has no duration after alignment",
        )
    return TimeRange.from_start_end(start, end), tuple(adjustments)


def _normalize_boundary(
    time: Time,
    analysis: SpeechEvidenceAnalysis,
    windows: tuple[TimeRange, ...],
    edit_rate: FrameRate,
    *,
    segment_index: int,
    is_start: bool,
    adjustments: list[str],
) -> Time:
    analyzed = analysis.analyzed_range
    if time < analyzed.start or time > analyzed.end:
        raise AiVoiceoverError(
            AiVoiceoverErrorCode.CUT_OUT_OF_RANGE,
            details=f"segment {segment_index} leaves the analyzed take",
        )
    if time == analyzed.start or time == analyzed.end:
        return time
    if any(window.start <= time <= window.end for window in windows):
        return time
    pause = _pause_at(analysis, time)
    if pause is None:
        pause = analysis.nearest_pause(time)
    if pause is not None:
        target = _clamp(time, pause)
        best: Time | None = None
        best_distance: Time | None = None
        for window in windows:
            if (
                window.start - CUT_SNAP_TOLERANCE
                <= target
                <= window.end + CUT_SNAP_TOLERANCE
            ):
                aligned = _clamp(target, window)
                # The tolerance governs the boundary that is actually written,
                # never the pre-alignment guess: a frame-aligned instant inside
                # a pause can sit further from the request than the pause edge
                # it was clamped to, and that extra distance is what the review
                # (and AIE-REQ-255) means by "moved".
                movement = _movement(time, aligned)
                if movement > CUT_SNAP_TOLERANCE:
                    continue
                if best_distance is None or movement < best_distance:
                    best, best_distance = aligned, movement
        if best is not None:
            if best == time:
                return time
            adjustments.append(
                f"{'in' if is_start else 'out'} "
                f"{seconds_text(time)} -> {seconds_text(best)} "
                f"(moved into a measured pause)"
            )
            return best
    raise AiVoiceoverError(
        AiVoiceoverErrorCode.CUT_NOT_ON_PAUSE,
        details=(
            f"segment {segment_index} {'in' if is_start else 'out'} point "
            f"{seconds_text(time)} is inside speech, not inside a measured "
            "pause"
            + _nearest_legal_note(time, windows)
        ),
    )


def _movement(left: Time, right: Time) -> Time:
    """The exact distance between two instants."""

    return right - left if left < right else left - right


def _nearest_legal_note(time: Time, windows: tuple[TimeRange, ...]) -> str:
    """Name the nearest legal cut when it exists but is out of tolerance."""

    nearest: Time | None = None
    for window in windows:
        instant = _clamp(time, window)
        if nearest is None or _movement(time, instant) < _movement(
            time, nearest
        ):
            nearest = instant
    if nearest is None:
        return ""
    return (
        "; the nearest legal cut "
        f"{seconds_text(nearest)} is "
        f"{seconds_text(_movement(time, nearest))} s "
        "away, beyond the "
        f"{seconds_text(CUT_SNAP_TOLERANCE)} s tolerance"
    )


def seconds_text(time: Time) -> str:
    """Exact seconds text of one time, without a float round-trip."""

    fraction = time.to_fraction()
    if fraction.denominator == 1:
        return str(fraction.numerator)
    return f"{fraction.numerator}/{fraction.denominator}"


def evidence_payload(evidence: AiSpeechEvidence) -> dict[str, object]:
    """The read-only evidence section one request carries to the provider.

    Only what the model must reason about is included: the transcript lines with
    their exact source spans, the measured pauses it may cut in, and the
    coverage
    limits of both. Asset names, paths and Stream bindings stay local; the
    identities are opaque values the model may echo but cannot invent.
    """

    if not isinstance(evidence, AiSpeechEvidence):
        raise TypeError("evidence must be an AiSpeechEvidence")
    analysis = evidence.analysis
    payload: dict[str, object] = {
        "schema": evidence.schema,
        "policy": SPEECH_EVIDENCE_POLICY,
        "revision": evidence.revision,
        "read_only": True,
        "asset_id": evidence.asset.asset_id,
        "video_stream_id": evidence.asset.video_stream_id,
        "audio_stream_id": evidence.asset.audio_stream_id,
        "analyzed_range_seconds": {
            "start": seconds_text(analysis.analyzed_range.start),
            "end": seconds_text(analysis.analyzed_range.end),
        },
        # Where the wording came from is disclosed, because a recognized
        # transcript can mis-hear a proper noun or a digit while a user-supplied
        # one cannot. The file name, the local path and the model directory stay
        # on this machine: only the timed text and the measured pauses describe
        # what the request needs.
        "transcript_source": _transcript_source_payload(evidence.transcript),
        "cue_count": evidence.cue_count,
        "transcript_coverage_seconds": seconds_text(
            evidence.covered_duration
        ),
        "speech_evidence": {
            "policy": analysis.policy,
            "analyzed_seconds": seconds_text(analysis.analyzed_range.duration),
            "speech_seconds": seconds_text(analysis.speech_duration),
            "threshold_dbfs_rounded": round(analysis.threshold_dbfs, 1),
            "pause_count": len(analysis.pauses),
            "pauses_seconds": [
                {
                    "start": seconds_text(pause.start),
                    "end": seconds_text(pause.end),
                }
                for pause in analysis.pauses
            ],
        },
        "transcript": [
            {
                "cue_index": cue.index,
                "start_seconds": seconds_text(cue.source_range.start),
                "end_seconds": seconds_text(cue.source_range.end),
                "text": cue.text,
                "start_basis": cue.start_basis,
                "end_basis": cue.end_basis,
            }
            for cue in evidence.cues
        ],
        "coverage_limits": _transcript_coverage_limits(evidence.transcript),
    }
    return payload


def _transcript_source_payload(transcript: AiTranscriptInput) -> dict[str, object]:
    """The closed provenance block of the wording the request carries."""

    if transcript.source is AiTranscriptSource.SRT_FILE:
        return {
            "kind": AiTranscriptSource.SRT_FILE.value,
            "writing": "human-written timed transcript",
        }
    return {
        "kind": AiTranscriptSource.LOCAL_ASR.value,
        "writing": "recognized on the user's machine",
        "model": transcript.model_id,
        "detected_language": transcript.language,
        "detected_language_probability_rounded": (
            None
            if transcript.language_probability is None
            else round(float(transcript.language_probability), 2)
        ),
    }


def _transcript_coverage_limits(transcript: AiTranscriptInput) -> str:
    """One honest sentence about what the wording and the pauses can prove."""

    if transcript.source is AiTranscriptSource.LOCAL_ASR:
        wording = (
            "The transcript was recognized from the take's own audio on the "
            "user's machine; a recognized word can be wrong even when its time "
            "range is right, so proper nouns and numbers must be treated as "
            "uncertain."
        )
    else:
        wording = (
            "The transcript is user-supplied text; its wording is not verified "
            "against the audio."
        )
    return (
        f"{wording} The pauses are measured by an energy gate, so a pause "
        "proves relative quiet, not a sentence boundary. Nothing outside the "
        "analyzed range was measured and no summary of the whole take is "
        "claimed."
    )


def evidence_payload_text(evidence: AiSpeechEvidence) -> str:
    """The evidence payload as bounded JSON text."""

    import json

    text = json.dumps(
        evidence_payload(evidence),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    if len(text) > MAX_EVIDENCE_CHARACTERS:
        raise AiVoiceoverError(
            AiVoiceoverErrorCode.EVIDENCE_TOO_LARGE,
            details=f"{len(text)} characters",
        )
    return text


def segment_basis(
    evidence: AiSpeechEvidence,
    source_range: TimeRange,
) -> tuple[str, ...]:
    """The transcript lines a segment actually keeps, for the review.

    A segment is described by the cues it *starts* in and *ends* in plus every
    cue it fully contains, so the reviewer can read what the cut preserved
    without replaying audio.
    """

    if not isinstance(source_range, TimeRange):
        raise TypeError("source_range must be a TimeRange")
    kept: list[str] = []
    for cue in evidence.cues:
        if source_range.overlaps(cue.source_range):
            kept.append(cue.text)
    return tuple(kept)


def _bounded_window(
    evidence: AiSpeechEvidence,
    source_range: TimeRange,
) -> TimeRange:
    """The requested window, clipped to what was actually measured."""

    if not isinstance(evidence, AiSpeechEvidence):
        raise TypeError("evidence must be an AiSpeechEvidence")
    if not isinstance(source_range, TimeRange):
        raise TypeError("source_range must be a TimeRange")
    analyzed = evidence.analysis.analyzed_range
    start = max(source_range.start, analyzed.start)
    end = min(source_range.end, analyzed.end)
    if end <= start:
        raise AiVoiceoverError(
            AiVoiceoverErrorCode.CUT_OUT_OF_RANGE,
            details="the requested window is outside the measured take",
        )
    return TimeRange(start, end - start)


def transcript_window_payload(
    evidence: AiSpeechEvidence,
    source_range: TimeRange,
) -> dict[str, object]:
    """The cues of one short window, as read-only follow-up evidence.

    Only text that is already in the frozen local evidence is returned: the SRT
    file is never read again and its name and path stay on this machine. A
    window with no timed line is reported as empty instead of being padded.
    """

    window = _bounded_window(evidence, source_range)
    cues = [
        cue
        for cue in evidence.cues
        if cue.source_range.overlaps(window)
    ]
    return {
        "schema": "movix.ai.transcript-window.v1",
        "read_only": True,
        "asset_id": evidence.asset.asset_id,
        "video_stream_id": evidence.asset.video_stream_id,
        "audio_stream_id": evidence.asset.audio_stream_id,
        "window_seconds": {
            "start": seconds_text(window.start),
            "end": seconds_text(window.end),
        },
        "cue_count": len(cues),
        "transcript": [
            {
                "cue_index": cue.index,
                "start_seconds": seconds_text(cue.source_range.start),
                "end_seconds": seconds_text(cue.source_range.end),
                "text": cue.text,
                "start_basis": cue.start_basis,
                "end_basis": cue.end_basis,
            }
            for cue in cues
        ],
        "coverage_limits": [
            "Only transcript lines that overlap this window are shown.",
            (
                "The wording was recognized on the user's machine from this "
                "take; it can be wrong even when the time range is right."
                if evidence.transcript.is_local_transcription
                else "The transcript is user-supplied text and its wording "
                "was not verified against the audio."
            ),
        ],
    }


def pause_detail_payload(
    evidence: AiSpeechEvidence,
    source_range: TimeRange,
) -> dict[str, object]:
    """The measured speech/pause spans of one short window.

    The spans come from the take's own already-measured audio evidence, so this
    reads no second audio and starts no new measurement. The gate values are
    included so the caller can see why a boundary landed where it did.
    """

    window = _bounded_window(evidence, source_range)
    analysis = evidence.analysis
    pauses = [
        span for span in analysis.pauses if span.overlaps(window)
    ]
    speech = [
        span for span in analysis.speech if span.overlaps(window)
    ]
    return {
        "schema": "movix.ai.pause-detail.v1",
        "read_only": True,
        "asset_id": evidence.asset.asset_id,
        "audio_stream_id": evidence.asset.audio_stream_id,
        "window_seconds": {
            "start": seconds_text(window.start),
            "end": seconds_text(window.end),
        },
        "policy": analysis.policy,
        "hop_seconds": seconds_text(analysis.hop),
        "threshold_dbfs_rounded": round(analysis.threshold_dbfs, 1),
        "pauses_seconds": [
            {
                "start": seconds_text(span.start),
                "end": seconds_text(span.end),
            }
            for span in pauses
        ],
        "speech_seconds": [
            {
                "start": seconds_text(span.start),
                "end": seconds_text(span.end),
            }
            for span in speech
        ],
        "coverage_limits": [
            "A measured pause proves relative quiet, not a sentence "
            "boundary or a semantic break.",
            "Only this window was measured; nothing outside it is implied.",
        ],
    }


@dataclass(frozen=True, slots=True)
class AiSpeechEvidenceFailure:
    """One typed end of a local evidence job; nothing was measured.

    ``retryable`` separates "try this take again" (an undecodable read, a
    recogniser that failed once) from "the user must act first" (a missing
    optional dependency, a model that is not installed or failed to verify).
    """

    code: str
    details: str = ""
    retryable: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code:
            raise TypeError("code must be a non-empty string")
        if not isinstance(self.details, str):
            raise TypeError("details must be a string")
        if not isinstance(self.retryable, bool):
            raise TypeError("retryable must be a bool")


class AiSpeechEvidenceJob:
    """One local voice-over evidence step of a user-supplied SRT on a thread.

    The job owns exactly one attempt: it reads the user's chosen transcript,
    measures the take and reports one terminal result to the caller's marshal
    function. It never sends anything, never touches a widget and never writes
    the Project. A cancel, a newer attempt or a closed owner drops the late
    result instead of resurrecting it.

    On-device transcription is a different job
    (:class:`movix.app._ai_local_asr.AiSpeechTranscriptionJob`) because it has
    its own install state and stages; both report through the same terminal
    values, so the task owner sees one evidence step either way.
    """

    def __init__(self, *, emit: Callable[[object], None]) -> None:
        if not callable(emit):
            raise TypeError("emit must be callable")
        self._emit = emit
        self._lock = threading.RLock()
        self._job_id = 0
        self._thread: threading.Thread | None = None
        self._cancelled = False
        self._closed = False

    @property
    def running(self) -> bool:
        with self._lock:
            return self._thread is not None

    def start(
        self,
        *,
        asset: AiVoiceoverAsset,
        selection: AiTranscriptSelection,
        edit_rate: FrameRate,
    ) -> bool:
        """Begin one attempt; refuses while another one is still running."""

        if not isinstance(asset, AiVoiceoverAsset):
            raise TypeError("asset must be an AiVoiceoverAsset")
        if not isinstance(selection, AiTranscriptSelection):
            raise TypeError("selection must be an AiTranscriptSelection")
        if selection.source is not AiTranscriptSource.SRT_FILE:
            raise ValueError("this job reads a file; it does not transcribe")
        if not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        with self._lock:
            if self._closed or self._thread is not None:
                return False
            self._job_id += 1
            job_id = self._job_id
            self._cancelled = False
            thread = threading.Thread(
                target=self._run,
                args=(job_id, asset, selection, edit_rate),
                name="movix-ai-speech-evidence",
                daemon=True,
            )
            self._thread = thread
        thread.start()
        return True

    def cancel(self) -> None:
        """Withdraw this attempt: no result of it is reported any more."""

        with self._lock:
            self._cancelled = True
            self._thread = None

    def close(self) -> None:
        self.cancel()
        with self._lock:
            self._closed = True

    def _is_cancelled(self, job_id: int) -> bool:
        with self._lock:
            return self._cancelled or self._closed or job_id != self._job_id

    def _run(
        self,
        job_id: int,
        asset: AiVoiceoverAsset,
        selection: AiTranscriptSelection,
        edit_rate: FrameRate,
    ) -> None:
        result: object | None
        try:
            transcript = read_transcript_input(
                selection,
                media_duration=asset.duration,
            )
            result = build_speech_evidence(
                asset,
                transcript=transcript,
                edit_rate=edit_rate,
                cancelled=lambda: self._is_cancelled(job_id),
            )
        except AiVoiceoverError as error:
            result = AiSpeechEvidenceFailure(
                error.code.value,
                error.details or "",
                retryable=True,
            )
        except AudioDecodeCancelled:
            result = None
        except (OSError, ValueError, TypeError, MemoryError) as error:
            result = AiSpeechEvidenceFailure(
                AiVoiceoverErrorCode.MEDIA_UNREADABLE.value,
                type(error).__name__,
            )
        with self._lock:
            if job_id != self._job_id:
                return
            self._thread = None
            cancelled = self._cancelled or self._closed
        if cancelled or result is None:
            return
        self._emit(result)


def transcript_file_text(
    path: Path,
) -> tuple[str, str]:
    """Read one user-chosen transcript file as text; never guess its encoding.

    UTF-8 (with an optional BOM) is the only accepted encoding: guessing would
    let a mis-decoded line become a "transcript" the model then reasons about.
    """

    try:
        raw = Path(path).read_bytes()
    except OSError as error:
        raise AiVoiceoverError(
            AiVoiceoverErrorCode.TRANSCRIPT_UNREADABLE,
            details=error.strerror or "unreadable file",
        ) from error
    if len(raw) > MAX_TRANSCRIPT_BYTES:
        raise AiVoiceoverError(AiVoiceoverErrorCode.TRANSCRIPT_TOO_LARGE)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise AiVoiceoverError(
            AiVoiceoverErrorCode.TRANSCRIPT_UNREADABLE,
            details="the transcript is not UTF-8 text",
        ) from error
    if not text.strip():
        raise AiVoiceoverError(AiVoiceoverErrorCode.TRANSCRIPT_EMPTY)
    return Path(path).name, text
