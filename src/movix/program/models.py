from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from fractions import Fraction
from typing import Final, TypeAlias

from movix.core import (
    ConformPolicy,
    ContainerStreamBinding,
    EntityId,
    FrameRate,
    LocalSemanticMediaTarget,
    OpaqueLegacyMediaTarget,
    ProgramCanvas,
    ProjectSemanticSnapshot,
    SemanticMediaTarget,
    StreamKind,
    Time,
    TimeRange,
    VideoDisplayTransform,
    VideoFrameRateMode,
)


PROGRAM_SEMANTICS_VERSION: Final = "movix.program_semantic_evaluation.v0.1"


class ProgramEvaluationMode(str, Enum):
    FULL = "full"
    TIME = "time"
    RANGE = "range"


class ProgramEvaluationStatus(str, Enum):
    SUCCESS = "success"
    INVALID = "invalid"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class ProgramTimeState(str, Enum):
    EMPTY = "empty"
    GAP = "gap"
    CONTENT = "content"
    EOS = "eos"
    AFTER_EOS = "after_eos"


class ProgramContentKind(str, Enum):
    GAP = "gap"
    VIDEO_ONLY = "video_only"
    AUDIO_ONLY = "audio_only"
    VIDEO_AUDIO = "video_audio"


class ProgramAudioKind(str, Enum):
    LINKED_ORIGINAL = "linked_original"
    CANONICAL_SILENCE = "canonical_silence"


class ProgramSilenceReason(str, Enum):
    PROGRAM_GAP = "program_gap"
    VISIBLE_VIDEO_UNLINKED = "visible_video_unlinked"
    VIDEO_ONLY_ASSET = "video_only_asset"


class ProgramFitMode(str, Enum):
    FIT = "fit"


class ProgramAlignment(str, Enum):
    CENTER = "center"


class ProgramBackground(str, Enum):
    BLACK = "black"


class ProgramResourceFact(str, Enum):
    MEDIA_BYTES = "media_bytes"
    EXACT_STREAM_BINDING = "exact_stream_binding"
    STABLE_MEDIA_REVISION = "stable_media_revision"
    VIDEO_PRESENTATION_TIMING = "video_presentation_timing"
    VIDEO_CODED_RASTER = "video_coded_raster"
    VIDEO_PIXEL_ASPECT_RATIO = "video_pixel_aspect_ratio"
    AUDIO_PRESENTATION_TIMING = "audio_presentation_timing"


class ProgramMediaRevisionConstraint(str, Enum):
    MATCH_ACCEPTED_BASELINE = "match_accepted_baseline"


class ProgramCapabilityKind(str, Enum):
    VIDEO_DECODE_EXACT_STREAM = "video_decode_exact_stream"
    VIDEO_SAMPLE_CONFORM = "video_sample_conform"
    VIDEO_DISPLAY_TRANSFORM = "video_display_transform"
    VIDEO_CANVAS_FIT = "video_canvas_fit"
    BLACK_CANVAS_BACKGROUND = "black_canvas_background"
    VIDEO_HARD_CUT = "video_hard_cut"
    AUDIO_DECODE_EXACT_STREAM = "audio_decode_exact_stream"
    LINKED_AUDIO_TIME_MAPPING = "linked_audio_time_mapping"
    CANONICAL_SILENCE = "canonical_silence"


class ProgramInvalidCode(str, Enum):
    INVALID_PROJECT_TYPE = "invalid_project_type"
    CORE_GRAPH_INVALID = "core_graph_invalid"
    PROJECT_SNAPSHOT_MISMATCH = "project_snapshot_mismatch"
    PROJECT_ID_MISMATCH = "project_id_mismatch"
    SEQUENCE_ID_MISMATCH = "sequence_id_mismatch"
    GRAPH_ID_MISMATCH = "graph_id_mismatch"
    NEGATIVE_TIME = "negative_time"
    RANGE_EMPTY = "range_empty"
    RANGE_REVERSED = "range_reversed"
    RANGE_STARTS_AT_OR_AFTER_EOS = "range_starts_at_or_after_eos"
    RANGE_CROSSES_EOS = "range_crosses_eos"


class ProgramUnsupportedCode(str, Enum):
    AUDIO_ONLY_PROGRAM = "audio_only_program"
    INDEPENDENT_AUDIO_CLIP = "independent_audio_clip"
    TEXT_CLIP = "text_clip"


class ProgramUnknownCode(str, Enum):
    UNRECOGNIZED_CORE_OBJECT = "unrecognized_core_object"
    UNRECOGNIZED_CORE_ENUM = "unrecognized_core_enum"
    REQUIRED_SEMANTIC_FACT_MISSING = "required_semantic_fact_missing"


def _require_entity_id(value: object, *, field_name: str) -> EntityId:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be an EntityId")
    if not value.strip():
        raise ValueError(f"{field_name} must be a non-empty EntityId")
    return value


def _require_time(value: object, *, field_name: str) -> Time:
    if not isinstance(value, Time):
        raise TypeError(f"{field_name} must be a Time")
    return value


def _require_optional_time(value: object, *, field_name: str) -> Time | None:
    if value is not None and not isinstance(value, Time):
        raise TypeError(f"{field_name} must be a Time or None")
    return value


def _require_non_negative_time(value: object, *, field_name: str) -> Time:
    resolved = _require_time(value, field_name=field_name)
    if resolved < Time.zero():
        raise ValueError(f"{field_name} must not be negative")
    return resolved


def _require_time_range(value: object, *, field_name: str) -> TimeRange:
    if not isinstance(value, TimeRange):
        raise TypeError(f"{field_name} must be a TimeRange")
    if value.start < Time.zero():
        raise ValueError(f"{field_name} start must not be negative")
    return value


def _require_source_key(
    value: object,
    *,
    field_name: str,
    kind: StreamKind,
) -> ProgramSourceKey:
    if not isinstance(value, ProgramSourceKey):
        raise TypeError(f"{field_name} must be a ProgramSourceKey")
    if value.kind is not kind:
        raise ValueError(f"{field_name} must identify a {kind.name} source")
    return value


def _require_conform(value: object, *, field_name: str) -> ConformPolicy:
    if not isinstance(value, ConformPolicy) or value not in (
        ConformPolicy.NONE,
        ConformPolicy.NEAREST_FRAME,
    ):
        raise TypeError(f"{field_name} must be a supported ConformPolicy")
    return value


def _canonical_resource_facts(value: object) -> tuple[ProgramResourceFact, ...]:
    if not isinstance(value, tuple):
        raise TypeError("required_facts must be a tuple")
    if any(not isinstance(fact, ProgramResourceFact) for fact in value):
        raise TypeError("required_facts must contain ProgramResourceFact values")
    present = set(value)
    return tuple(fact for fact in ProgramResourceFact if fact in present)


def _canonical_entity_ids(value: object) -> tuple[EntityId, ...]:
    if not isinstance(value, tuple):
        raise TypeError("related_entity_ids must be a tuple")
    validated = (
        _require_entity_id(entity_id, field_name="related_entity_ids item")
        for entity_id in value
    )
    return tuple(sorted(set(validated)))


@dataclass(frozen=True, slots=True)
class ProgramInputCorrelation:
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId
    project_revision: int
    project_snapshot: ProjectSemanticSnapshot

    def __post_init__(self) -> None:
        _require_entity_id(self.session_id, field_name="session_id")
        _require_entity_id(self.project_id, field_name="project_id")
        _require_entity_id(self.sequence_id, field_name="sequence_id")
        _require_entity_id(self.graph_id, field_name="graph_id")
        if (
            isinstance(self.project_revision, bool)
            or not isinstance(self.project_revision, int)
            or self.project_revision < 0
        ):
            raise ValueError(
                "project_revision must be a non-bool non-negative integer"
            )
        if not isinstance(self.project_snapshot, ProjectSemanticSnapshot):
            raise TypeError("project_snapshot must be a ProjectSemanticSnapshot")


@dataclass(frozen=True, slots=True)
class FullProgramQuery:
    mode: ProgramEvaluationMode = field(
        init=False,
        default=ProgramEvaluationMode.FULL,
    )


@dataclass(frozen=True, slots=True)
class ProgramTimeQuery:
    at: Time
    mode: ProgramEvaluationMode = field(
        init=False,
        default=ProgramEvaluationMode.TIME,
    )

    def __post_init__(self) -> None:
        _require_time(self.at, field_name="at")


@dataclass(frozen=True, slots=True)
class ProgramRangeRequest:
    start: Time
    duration: Time
    mode: ProgramEvaluationMode = field(
        init=False,
        default=ProgramEvaluationMode.RANGE,
    )

    def __post_init__(self) -> None:
        _require_time(self.start, field_name="start")
        _require_time(self.duration, field_name="duration")


ProgramEvaluationQuery: TypeAlias = (
    FullProgramQuery | ProgramTimeQuery | ProgramRangeRequest
)


@dataclass(frozen=True, slots=True)
class ProgramCanvasIntent:
    canvas: ProgramCanvas
    fit_mode: ProgramFitMode
    alignment: ProgramAlignment
    background: ProgramBackground
    crop: bool
    stretch: bool

    def __post_init__(self) -> None:
        if not isinstance(self.canvas, ProgramCanvas):
            raise TypeError("canvas must be a ProgramCanvas")
        if not isinstance(self.fit_mode, ProgramFitMode):
            raise TypeError("fit_mode must be a ProgramFitMode")
        if self.fit_mode is not ProgramFitMode.FIT:
            raise ValueError("fit_mode must be ProgramFitMode.FIT")
        if not isinstance(self.alignment, ProgramAlignment):
            raise TypeError("alignment must be a ProgramAlignment")
        if self.alignment is not ProgramAlignment.CENTER:
            raise ValueError("alignment must be ProgramAlignment.CENTER")
        if not isinstance(self.background, ProgramBackground):
            raise TypeError("background must be a ProgramBackground")
        if self.background is not ProgramBackground.BLACK:
            raise ValueError("background must be ProgramBackground.BLACK")
        if not isinstance(self.crop, bool):
            raise TypeError("crop must be a bool")
        if not isinstance(self.stretch, bool):
            raise TypeError("stretch must be a bool")
        if self.crop or self.stretch:
            raise ValueError("v0.1 canvas intent forbids crop and stretch")


@dataclass(frozen=True, slots=True)
class ProgramHeader:
    semantics_version: str
    program_start: Time
    content_end: Time
    eos: Time
    edit_rate: FrameRate
    canvas_intent: ProgramCanvasIntent

    def __post_init__(self) -> None:
        if not isinstance(self.semantics_version, str):
            raise TypeError("semantics_version must be a string")
        if self.semantics_version != PROGRAM_SEMANTICS_VERSION:
            raise ValueError(
                f"semantics_version must be {PROGRAM_SEMANTICS_VERSION!r}"
            )
        program_start = _require_time(
            self.program_start,
            field_name="program_start",
        )
        content_end = _require_time(self.content_end, field_name="content_end")
        eos = _require_time(self.eos, field_name="eos")
        if program_start != Time.zero():
            raise ValueError("program_start must equal Time.zero()")
        if content_end < Time.zero():
            raise ValueError("content_end must not be negative")
        if content_end != eos:
            raise ValueError("content_end and eos must be equal")
        if not isinstance(self.edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        if not isinstance(self.canvas_intent, ProgramCanvasIntent):
            raise TypeError("canvas_intent must be a ProgramCanvasIntent")


@dataclass(frozen=True, slots=True)
class ProgramSourceKey:
    asset_id: EntityId
    stream_id: EntityId
    kind: StreamKind

    def __post_init__(self) -> None:
        _require_entity_id(self.asset_id, field_name="asset_id")
        _require_entity_id(self.stream_id, field_name="stream_id")
        if not isinstance(self.kind, StreamKind) or self.kind not in (
            StreamKind.VIDEO,
            StreamKind.AUDIO,
        ):
            raise TypeError("kind must be StreamKind.VIDEO or StreamKind.AUDIO")


@dataclass(frozen=True, slots=True)
class ProgramVideoSpan:
    track_id: EntityId
    clip_id: EntityId
    source: ProgramSourceKey
    timeline_range: TimeRange
    source_range: TimeRange
    conform: ConformPolicy

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_source_key(
            self.source,
            field_name="source",
            kind=StreamKind.VIDEO,
        )
        timeline_range = _require_time_range(
            self.timeline_range,
            field_name="timeline_range",
        )
        source_range = _require_time_range(
            self.source_range,
            field_name="source_range",
        )
        if timeline_range.duration != source_range.duration:
            raise ValueError(
                "video timeline_range and source_range durations must match"
            )
        _require_conform(self.conform, field_name="conform")


@dataclass(frozen=True, slots=True)
class ProgramAudioSpan:
    link_id: EntityId
    track_id: EntityId
    clip_id: EntityId
    source: ProgramSourceKey
    linked_video_source: ProgramSourceKey
    timeline_range: TimeRange
    source_range: TimeRange

    def __post_init__(self) -> None:
        _require_entity_id(self.link_id, field_name="link_id")
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.clip_id, field_name="clip_id")
        source = _require_source_key(
            self.source,
            field_name="source",
            kind=StreamKind.AUDIO,
        )
        linked_video_source = _require_source_key(
            self.linked_video_source,
            field_name="linked_video_source",
            kind=StreamKind.VIDEO,
        )
        if source.asset_id != linked_video_source.asset_id:
            raise ValueError(
                "linked audio and video sources must belong to the same Asset"
            )
        timeline_range = _require_time_range(
            self.timeline_range,
            field_name="timeline_range",
        )
        source_range = _require_time_range(
            self.source_range,
            field_name="source_range",
        )
        if timeline_range.duration != source_range.duration:
            raise ValueError(
                "audio timeline_range and source_range durations must match"
            )


@dataclass(frozen=True, slots=True)
class ProgramAudioSilence:
    timeline_range: TimeRange
    reason: ProgramSilenceReason

    def __post_init__(self) -> None:
        _require_time_range(self.timeline_range, field_name="timeline_range")
        if not isinstance(self.reason, ProgramSilenceReason):
            raise TypeError("reason must be a ProgramSilenceReason")


ProgramSegmentAudio: TypeAlias = ProgramAudioSpan | ProgramAudioSilence


@dataclass(frozen=True, slots=True)
class ProgramSegment:
    timeline_range: TimeRange
    content_kind: ProgramContentKind
    video: ProgramVideoSpan | None
    audio: ProgramSegmentAudio

    def __post_init__(self) -> None:
        timeline_range = _require_time_range(
            self.timeline_range,
            field_name="timeline_range",
        )
        if not isinstance(self.content_kind, ProgramContentKind):
            raise TypeError("content_kind must be a ProgramContentKind")
        if self.video is not None and not isinstance(self.video, ProgramVideoSpan):
            raise TypeError("video must be a ProgramVideoSpan or None")
        if not isinstance(self.audio, (ProgramAudioSpan, ProgramAudioSilence)):
            raise TypeError(
                "audio must be a ProgramAudioSpan or ProgramAudioSilence"
            )

        if self.video is not None and self.video.timeline_range != timeline_range:
            raise ValueError("video timeline_range must equal segment timeline_range")
        if self.audio.timeline_range != timeline_range:
            raise ValueError("audio timeline_range must equal segment timeline_range")

        if self.content_kind is ProgramContentKind.GAP:
            if self.video is not None:
                raise ValueError("GAP segment must not contain video")
            if not isinstance(self.audio, ProgramAudioSilence) or (
                self.audio.reason is not ProgramSilenceReason.PROGRAM_GAP
            ):
                raise ValueError(
                    "GAP segment requires PROGRAM_GAP canonical silence"
                )
            return

        if self.content_kind is ProgramContentKind.VIDEO_ONLY:
            if self.video is None:
                raise ValueError("VIDEO_ONLY segment requires video")
            if not isinstance(
                self.audio,
                ProgramAudioSilence,
            ) or self.audio.reason not in (
                ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED,
                ProgramSilenceReason.VIDEO_ONLY_ASSET,
            ):
                raise ValueError(
                    "VIDEO_ONLY segment requires non-gap canonical silence"
                )
            return

        if self.content_kind is ProgramContentKind.VIDEO_AUDIO:
            if self.video is None or not isinstance(self.audio, ProgramAudioSpan):
                raise ValueError(
                    "VIDEO_AUDIO segment requires video and linked audio"
                )
            if self.audio.linked_video_source != self.video.source:
                raise ValueError(
                    "linked audio source must identify the segment video source"
                )
            if self.audio.track_id == self.video.track_id:
                raise ValueError("linked audio and video must use distinct Tracks")
            if self.audio.clip_id == self.video.clip_id:
                raise ValueError("linked audio and video must use distinct Clips")
            return

        raise ValueError("AUDIO_ONLY success segments are not supported in v0.1")


@dataclass(frozen=True, slots=True)
class ProgramInstantVideo:
    track_id: EntityId
    clip_id: EntityId
    source: ProgramSourceKey
    frame_time: Time
    source_time: Time
    sample_time: Time
    source_frame: int | None
    conform: ConformPolicy

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_source_key(
            self.source,
            field_name="source",
            kind=StreamKind.VIDEO,
        )
        _require_non_negative_time(self.frame_time, field_name="frame_time")
        source_time = _require_non_negative_time(
            self.source_time,
            field_name="source_time",
        )
        sample_time = _require_non_negative_time(
            self.sample_time,
            field_name="sample_time",
        )
        if self.source_frame is not None and (
            isinstance(self.source_frame, bool)
            or not isinstance(self.source_frame, int)
            or self.source_frame < 0
        ):
            raise ValueError(
                "source_frame must be a non-bool non-negative integer or None"
            )
        conform = _require_conform(self.conform, field_name="conform")
        if conform is ConformPolicy.NONE and sample_time != source_time:
            raise ValueError("conform NONE requires sample_time == source_time")
        if (
            conform is ConformPolicy.NEAREST_FRAME
            and self.source_frame is None
        ):
            raise ValueError("NEAREST_FRAME requires a resolved source_frame")


@dataclass(frozen=True, slots=True)
class ProgramInstantAudio:
    link_id: EntityId
    track_id: EntityId
    clip_id: EntityId
    source: ProgramSourceKey
    linked_video_source: ProgramSourceKey
    program_time: Time
    source_time: Time
    kind: ProgramAudioKind = field(
        init=False,
        default=ProgramAudioKind.LINKED_ORIGINAL,
    )

    def __post_init__(self) -> None:
        _require_entity_id(self.link_id, field_name="link_id")
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.clip_id, field_name="clip_id")
        source = _require_source_key(
            self.source,
            field_name="source",
            kind=StreamKind.AUDIO,
        )
        linked_video_source = _require_source_key(
            self.linked_video_source,
            field_name="linked_video_source",
            kind=StreamKind.VIDEO,
        )
        if source.asset_id != linked_video_source.asset_id:
            raise ValueError(
                "linked audio and video sources must belong to the same Asset"
            )
        _require_non_negative_time(self.program_time, field_name="program_time")
        _require_non_negative_time(self.source_time, field_name="source_time")


@dataclass(frozen=True, slots=True)
class ProgramInstantSilence:
    reason: ProgramSilenceReason
    program_time: Time
    kind: ProgramAudioKind = field(
        init=False,
        default=ProgramAudioKind.CANONICAL_SILENCE,
    )

    def __post_init__(self) -> None:
        if not isinstance(self.reason, ProgramSilenceReason):
            raise TypeError("reason must be a ProgramSilenceReason")
        _require_non_negative_time(self.program_time, field_name="program_time")


def _frame_time_at(at: Time, edit_rate: FrameRate) -> Time:
    frame_position = at.to_fraction() * Fraction(
        edit_rate.numerator,
        edit_rate.denominator,
    )
    frame_index = frame_position.numerator // frame_position.denominator
    return Time.frames(frame_index, edit_rate)


@dataclass(frozen=True, slots=True)
class ProgramInstantSemantics:
    header: ProgramHeader
    at: Time
    state: ProgramTimeState
    content_kind: ProgramContentKind | None
    video: ProgramInstantVideo | None
    audio: ProgramInstantAudio | ProgramInstantSilence | None

    def __post_init__(self) -> None:
        if not isinstance(self.header, ProgramHeader):
            raise TypeError("header must be a ProgramHeader")
        at = _require_non_negative_time(self.at, field_name="at")
        if not isinstance(self.state, ProgramTimeState):
            raise TypeError("state must be a ProgramTimeState")
        if self.content_kind is not None and not isinstance(
            self.content_kind,
            ProgramContentKind,
        ):
            raise TypeError(
                "content_kind must be a ProgramContentKind or None"
            )
        if self.video is not None and not isinstance(
            self.video,
            ProgramInstantVideo,
        ):
            raise TypeError("video must be a ProgramInstantVideo or None")
        if self.audio is not None and not isinstance(
            self.audio,
            (ProgramInstantAudio, ProgramInstantSilence),
        ):
            raise TypeError(
                "audio must be a ProgramInstantAudio, ProgramInstantSilence, "
                "or None"
            )

        self._validate_time_state(at)
        self._validate_content_combination(at)

    def _validate_time_state(self, at: Time) -> None:
        eos = self.header.eos
        if eos == Time.zero():
            expected = (
                ProgramTimeState.EMPTY
                if at == Time.zero()
                else ProgramTimeState.AFTER_EOS
            )
            if self.state is not expected:
                raise ValueError("empty Program time state does not match at/EOS")
            return

        if at < eos:
            if self.state not in (ProgramTimeState.GAP, ProgramTimeState.CONTENT):
                raise ValueError("in-Program time requires GAP or CONTENT state")
        elif at == eos:
            if self.state is not ProgramTimeState.EOS:
                raise ValueError("at == EOS requires EOS state")
        elif self.state is not ProgramTimeState.AFTER_EOS:
            raise ValueError("at > EOS requires AFTER_EOS state")

    def _validate_content_combination(self, at: Time) -> None:
        if self.state in (
            ProgramTimeState.EMPTY,
            ProgramTimeState.EOS,
            ProgramTimeState.AFTER_EOS,
        ):
            if any(
                value is not None
                for value in (self.content_kind, self.video, self.audio)
            ):
                raise ValueError(
                    "EMPTY/EOS/AFTER_EOS must not retain Program content"
                )
            return

        if self.state is ProgramTimeState.GAP:
            if self.content_kind is not ProgramContentKind.GAP:
                raise ValueError("GAP state requires GAP content_kind")
            if self.video is not None:
                raise ValueError("GAP state must not contain video")
            if not isinstance(self.audio, ProgramInstantSilence) or (
                self.audio.reason is not ProgramSilenceReason.PROGRAM_GAP
            ):
                raise ValueError("GAP state requires PROGRAM_GAP silence")
            if self.audio.program_time != at:
                raise ValueError("instant silence program_time must equal at")
            return

        if self.content_kind is ProgramContentKind.VIDEO_ONLY:
            if self.video is None:
                raise ValueError("VIDEO_ONLY content requires instant video")
            if not isinstance(
                self.audio,
                ProgramInstantSilence,
            ) or self.audio.reason not in (
                ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED,
                ProgramSilenceReason.VIDEO_ONLY_ASSET,
            ):
                raise ValueError(
                    "VIDEO_ONLY content requires non-gap canonical silence"
                )
            if self.audio.program_time != at:
                raise ValueError("instant silence program_time must equal at")
        elif self.content_kind is ProgramContentKind.VIDEO_AUDIO:
            if self.video is None or not isinstance(
                self.audio,
                ProgramInstantAudio,
            ):
                raise ValueError(
                    "VIDEO_AUDIO content requires instant video and linked audio"
                )
            if self.audio.program_time != at:
                raise ValueError("instant audio program_time must equal at")
            if self.audio.linked_video_source != self.video.source:
                raise ValueError(
                    "instant linked audio must identify the selected video source"
                )
            if self.audio.track_id == self.video.track_id:
                raise ValueError("linked audio and video must use distinct Tracks")
            if self.audio.clip_id == self.video.clip_id:
                raise ValueError("linked audio and video must use distinct Clips")
        else:
            raise ValueError(
                "CONTENT state requires VIDEO_ONLY or VIDEO_AUDIO content"
            )

        expected_frame_time = _frame_time_at(at, self.header.edit_rate)
        if self.video.frame_time != expected_frame_time:
            raise ValueError(
                "instant video frame_time must be floor(at * edit_rate) / "
                "edit_rate"
            )


def _require_segments(value: object) -> tuple[ProgramSegment, ...]:
    if not isinstance(value, tuple):
        raise TypeError("segments must be a tuple")
    if any(not isinstance(segment, ProgramSegment) for segment in value):
        raise TypeError("segments must contain ProgramSegment values")
    return value


def _validate_segment_partition(
    segments: tuple[ProgramSegment, ...],
    *,
    start: Time,
    end: Time,
) -> None:
    if not segments:
        raise ValueError("a non-empty Program interval requires segments")
    expected_start = start
    for segment in segments:
        if segment.timeline_range.start != expected_start:
            raise ValueError(
                "segments must be ordered and partition the requested interval"
            )
        expected_start = segment.timeline_range.end
    if expected_start != end:
        raise ValueError("segments must end at the requested interval boundary")


@dataclass(frozen=True, slots=True)
class ProgramFullSemantics:
    header: ProgramHeader
    is_empty: bool
    segments: tuple[ProgramSegment, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.header, ProgramHeader):
            raise TypeError("header must be a ProgramHeader")
        if not isinstance(self.is_empty, bool):
            raise TypeError("is_empty must be a bool")
        segments = _require_segments(self.segments)

        if self.header.eos == Time.zero():
            if not self.is_empty or segments:
                raise ValueError(
                    "empty full semantics require is_empty=True and no segments"
                )
            return

        if self.is_empty:
            raise ValueError("non-empty full semantics require is_empty=False")
        _validate_segment_partition(
            segments,
            start=Time.zero(),
            end=self.header.eos,
        )


@dataclass(frozen=True, slots=True)
class ProgramRangeSemantics:
    header: ProgramHeader
    requested_range: TimeRange
    segments: tuple[ProgramSegment, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.header, ProgramHeader):
            raise TypeError("header must be a ProgramHeader")
        requested_range = _require_time_range(
            self.requested_range,
            field_name="requested_range",
        )
        if requested_range.start >= self.header.eos:
            raise ValueError("requested_range must start before EOS")
        if requested_range.end > self.header.eos:
            raise ValueError("requested_range must not cross EOS")
        segments = _require_segments(self.segments)
        _validate_segment_partition(
            segments,
            start=requested_range.start,
            end=requested_range.end,
        )


ProgramSemantics: TypeAlias = (
    ProgramFullSemantics | ProgramInstantSemantics | ProgramRangeSemantics
)


_VIDEO_REQUIRED_FACTS = (
    ProgramResourceFact.MEDIA_BYTES,
    ProgramResourceFact.EXACT_STREAM_BINDING,
    ProgramResourceFact.STABLE_MEDIA_REVISION,
    ProgramResourceFact.VIDEO_PRESENTATION_TIMING,
    ProgramResourceFact.VIDEO_CODED_RASTER,
    ProgramResourceFact.VIDEO_PIXEL_ASPECT_RATIO,
)

_AUDIO_REQUIRED_FACTS = (
    ProgramResourceFact.MEDIA_BYTES,
    ProgramResourceFact.EXACT_STREAM_BINDING,
    ProgramResourceFact.STABLE_MEDIA_REVISION,
    ProgramResourceFact.AUDIO_PRESENTATION_TIMING,
)


@dataclass(frozen=True, slots=True)
class ProgramSourceDependency:
    source: ProgramSourceKey
    semantic_media_target: SemanticMediaTarget
    binding: ContainerStreamBinding | None
    presentation_offset: Time
    declared_duration: Time | None
    frame_rate_mode: VideoFrameRateMode | None
    frame_rate: FrameRate | None
    declared_sample_rate: int | None
    display_transform: VideoDisplayTransform | None
    media_revision_constraint: ProgramMediaRevisionConstraint
    required_facts: tuple[ProgramResourceFact, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.source, ProgramSourceKey):
            raise TypeError("source must be a ProgramSourceKey")
        if not isinstance(
            self.semantic_media_target,
            (LocalSemanticMediaTarget, OpaqueLegacyMediaTarget),
        ):
            raise TypeError(
                "semantic_media_target must be a SemanticMediaTarget"
            )
        if self.binding is not None:
            if not isinstance(self.binding, ContainerStreamBinding):
                raise TypeError("binding must be a ContainerStreamBinding or None")
            if self.binding.kind is not self.source.kind:
                raise ValueError("binding kind must match source kind")

        presentation_offset = _require_time(
            self.presentation_offset,
            field_name="presentation_offset",
        )
        if presentation_offset < Time.zero():
            raise ValueError("presentation_offset must not be negative")
        declared_duration = _require_optional_time(
            self.declared_duration,
            field_name="declared_duration",
        )
        if declared_duration is not None and declared_duration <= Time.zero():
            raise ValueError("declared_duration must be greater than zero")

        if self.frame_rate_mode is not None and not isinstance(
            self.frame_rate_mode,
            VideoFrameRateMode,
        ):
            raise TypeError("frame_rate_mode must be a VideoFrameRateMode or None")
        if self.frame_rate is not None and not isinstance(self.frame_rate, FrameRate):
            raise TypeError("frame_rate must be a FrameRate or None")
        if self.declared_sample_rate is not None and (
            isinstance(self.declared_sample_rate, bool)
            or not isinstance(self.declared_sample_rate, int)
            or self.declared_sample_rate <= 0
        ):
            raise ValueError(
                "declared_sample_rate must be a non-bool positive integer or None"
            )
        if self.display_transform is not None and not isinstance(
            self.display_transform,
            VideoDisplayTransform,
        ):
            raise TypeError(
                "display_transform must be a VideoDisplayTransform or None"
            )
        if not isinstance(
            self.media_revision_constraint,
            ProgramMediaRevisionConstraint,
        ):
            raise TypeError(
                "media_revision_constraint must be a "
                "ProgramMediaRevisionConstraint"
            )
        if (
            self.media_revision_constraint
            is not ProgramMediaRevisionConstraint.MATCH_ACCEPTED_BASELINE
        ):
            raise ValueError(
                "media_revision_constraint must be MATCH_ACCEPTED_BASELINE"
            )

        required_facts = _canonical_resource_facts(self.required_facts)
        if self.source.kind is StreamKind.VIDEO:
            self._validate_video_fields(required_facts)
        else:
            self._validate_audio_fields(required_facts)
        object.__setattr__(self, "required_facts", required_facts)

    def _validate_video_fields(
        self,
        required_facts: tuple[ProgramResourceFact, ...],
    ) -> None:
        if self.frame_rate_mode is None:
            raise ValueError("video dependency requires frame_rate_mode")
        if self.display_transform is None:
            raise ValueError("video dependency requires display_transform")
        if self.declared_sample_rate is not None:
            raise ValueError("video dependency forbids declared_sample_rate")
        if self.frame_rate_mode is VideoFrameRateMode.CONSTANT:
            if self.frame_rate is None:
                raise ValueError("constant video dependency requires frame_rate")
        elif self.frame_rate is not None:
            raise ValueError(
                "non-constant video dependency must not declare frame_rate"
            )
        if required_facts != _VIDEO_REQUIRED_FACTS:
            raise ValueError("video dependency required_facts do not match v0.1")

    def _validate_audio_fields(
        self,
        required_facts: tuple[ProgramResourceFact, ...],
    ) -> None:
        if self.frame_rate_mode is not None:
            raise ValueError("audio dependency forbids frame_rate_mode")
        if self.frame_rate is not None:
            raise ValueError("audio dependency forbids frame_rate")
        if self.display_transform is not None:
            raise ValueError("audio dependency forbids display_transform")
        if required_facts != _AUDIO_REQUIRED_FACTS:
            raise ValueError("audio dependency required_facts do not match v0.1")


@dataclass(frozen=True, slots=True)
class ProgramCapabilityRequirement:
    kind: ProgramCapabilityKind
    source: ProgramSourceKey | None = None
    link_id: EntityId | None = None
    conform: ConformPolicy | None = None
    display_transform: VideoDisplayTransform | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ProgramCapabilityKind):
            raise TypeError("kind must be a ProgramCapabilityKind")
        if self.source is not None and not isinstance(self.source, ProgramSourceKey):
            raise TypeError("source must be a ProgramSourceKey or None")
        if self.link_id is not None:
            _require_entity_id(self.link_id, field_name="link_id")
        if self.conform is not None:
            if not isinstance(self.conform, ConformPolicy) or self.conform not in (
                ConformPolicy.NONE,
                ConformPolicy.NEAREST_FRAME,
            ):
                raise TypeError("conform must be a supported ConformPolicy or None")
        if self.display_transform is not None and not isinstance(
            self.display_transform,
            VideoDisplayTransform,
        ):
            raise TypeError(
                "display_transform must be a VideoDisplayTransform or None"
            )

        if self.kind is ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM:
            self._require_video_source()
            self._require_absent("link_id", "conform", "display_transform")
        elif self.kind is ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM:
            self._require_video_source()
            if self.conform is None:
                raise ValueError("video sample conform requires conform")
            self._require_absent("link_id", "display_transform")
        elif self.kind is ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM:
            self._require_video_source()
            if self.display_transform is None:
                raise ValueError("video display transform requires transform")
            self._require_absent("link_id", "conform")
        elif self.kind is ProgramCapabilityKind.VIDEO_CANVAS_FIT:
            self._require_video_source()
            self._require_absent("link_id", "conform", "display_transform")
        elif self.kind in (
            ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND,
            ProgramCapabilityKind.VIDEO_HARD_CUT,
            ProgramCapabilityKind.CANONICAL_SILENCE,
        ):
            self._require_absent(
                "source",
                "link_id",
                "conform",
                "display_transform",
            )
        elif self.kind is ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM:
            self._require_audio_source()
            self._require_absent("link_id", "conform", "display_transform")
        elif self.kind is ProgramCapabilityKind.LINKED_AUDIO_TIME_MAPPING:
            self._require_audio_source()
            if self.link_id is None:
                raise ValueError("linked audio mapping requires link_id")
            self._require_absent("conform", "display_transform")

    def _require_video_source(self) -> None:
        if self.source is None or self.source.kind is not StreamKind.VIDEO:
            raise ValueError("capability requires an exact VIDEO source")

    def _require_audio_source(self) -> None:
        if self.source is None or self.source.kind is not StreamKind.AUDIO:
            raise ValueError("capability requires an exact AUDIO source")

    def _require_absent(self, *field_names: str) -> None:
        if any(getattr(self, field_name) is not None for field_name in field_names):
            joined = ", ".join(field_names)
            raise ValueError(f"capability forbids populated fields: {joined}")


_IDENTITY_MISMATCH_CODES = frozenset(
    (
        ProgramInvalidCode.PROJECT_ID_MISMATCH,
        ProgramInvalidCode.SEQUENCE_ID_MISMATCH,
        ProgramInvalidCode.GRAPH_ID_MISMATCH,
    )
)

_TIME_RANGE_INVALID_CODES = frozenset(
    (
        ProgramInvalidCode.NEGATIVE_TIME,
        ProgramInvalidCode.RANGE_EMPTY,
        ProgramInvalidCode.RANGE_REVERSED,
        ProgramInvalidCode.RANGE_STARTS_AT_OR_AFTER_EOS,
        ProgramInvalidCode.RANGE_CROSSES_EOS,
    )
)


@dataclass(frozen=True, slots=True)
class ProgramEvaluationIssue:
    code: ProgramInvalidCode | ProgramUnsupportedCode | ProgramUnknownCode
    path: str
    entity_id: EntityId | None = None
    at: Time | None = None
    time_range: TimeRange | None = None
    expected_id: EntityId | None = None
    actual_id: EntityId | None = None
    detected_content_kind: ProgramContentKind | None = None
    related_entity_ids: tuple[EntityId, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(
            self.code,
            (ProgramInvalidCode, ProgramUnsupportedCode, ProgramUnknownCode),
        ):
            raise TypeError("code must be a closed Program evaluation issue code")
        if not isinstance(self.path, str):
            raise TypeError("path must be a string")
        if not self.path.strip():
            raise ValueError("path must be non-empty")

        for field_name, value in (
            ("entity_id", self.entity_id),
            ("expected_id", self.expected_id),
            ("actual_id", self.actual_id),
        ):
            if value is not None:
                _require_entity_id(value, field_name=field_name)
        if self.at is not None and not isinstance(self.at, Time):
            raise TypeError("at must be a Time or None")
        if self.time_range is not None and not isinstance(self.time_range, TimeRange):
            raise TypeError("time_range must be a TimeRange or None")
        if self.detected_content_kind is not None and not isinstance(
            self.detected_content_kind,
            ProgramContentKind,
        ):
            raise TypeError(
                "detected_content_kind must be a ProgramContentKind or None"
            )

        related_entity_ids = _canonical_entity_ids(self.related_entity_ids)
        allowed_fields = self._allowed_optional_fields()
        populated_fields = {
            field_name
            for field_name, populated in (
                ("entity_id", self.entity_id is not None),
                ("at", self.at is not None),
                ("time_range", self.time_range is not None),
                ("expected_id", self.expected_id is not None),
                ("actual_id", self.actual_id is not None),
                (
                    "detected_content_kind",
                    self.detected_content_kind is not None,
                ),
                ("related_entity_ids", bool(related_entity_ids)),
            )
            if populated
        }
        disallowed_fields = populated_fields - allowed_fields
        if disallowed_fields:
            disallowed = ", ".join(sorted(disallowed_fields))
            raise ValueError(f"issue code forbids populated fields: {disallowed}")
        object.__setattr__(self, "related_entity_ids", related_entity_ids)

    def _allowed_optional_fields(self) -> frozenset[str]:
        if self.code in _IDENTITY_MISMATCH_CODES:
            return frozenset(("expected_id", "actual_id"))
        if self.code is ProgramInvalidCode.CORE_GRAPH_INVALID:
            return frozenset(("entity_id", "related_entity_ids"))
        if self.code in _TIME_RANGE_INVALID_CODES:
            return frozenset(("at", "time_range"))
        if isinstance(self.code, ProgramUnsupportedCode):
            return frozenset(
                ("entity_id", "detected_content_kind", "related_entity_ids")
            )
        if isinstance(self.code, ProgramUnknownCode):
            return frozenset(("entity_id", "related_entity_ids"))
        return frozenset()


_CAPABILITY_SORT_RANK = {
    ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM: 1,
    ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM: 2,
    ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM: 3,
    ProgramCapabilityKind.VIDEO_CANVAS_FIT: 4,
    ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND: 5,
    ProgramCapabilityKind.VIDEO_HARD_CUT: 6,
    ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM: 7,
    ProgramCapabilityKind.LINKED_AUDIO_TIME_MAPPING: 8,
    ProgramCapabilityKind.CANONICAL_SILENCE: 9,
}


def _canonical_source_dependencies(
    value: object,
) -> tuple[ProgramSourceDependency, ...]:
    if not isinstance(value, tuple):
        raise TypeError("source_dependencies must be a tuple")
    unique: list[ProgramSourceDependency] = []
    for dependency in value:
        if not isinstance(dependency, ProgramSourceDependency):
            raise TypeError(
                "source_dependencies must contain ProgramSourceDependency values"
            )
        if dependency not in unique:
            unique.append(dependency)

    ordered = tuple(
        sorted(
            unique,
            key=lambda dependency: (
                dependency.source.kind.value,
                dependency.source.asset_id,
                dependency.source.stream_id,
            ),
        )
    )
    keys: set[tuple[str, EntityId, EntityId]] = set()
    for dependency in ordered:
        key = (
            dependency.source.kind.value,
            dependency.source.asset_id,
            dependency.source.stream_id,
        )
        if key in keys:
            raise ValueError(
                "one source cannot have conflicting ProgramSourceDependency values"
            )
        keys.add(key)
    return ordered


def _capability_sort_key(
    requirement: ProgramCapabilityRequirement,
) -> tuple[int, str, str, str, str, int, int]:
    source = requirement.source
    transform = requirement.display_transform
    rotation, mirror = (
        (-1, -1)
        if transform is None
        else (
            transform.rotation_degrees_cw,
            int(transform.mirrored_horizontally),
        )
    )
    return (
        _CAPABILITY_SORT_RANK[requirement.kind],
        "" if source is None else source.asset_id,
        "" if source is None else source.stream_id,
        "" if requirement.link_id is None else requirement.link_id,
        "" if requirement.conform is None else requirement.conform.value,
        rotation,
        mirror,
    )


def _canonical_capability_requirements(
    value: object,
) -> tuple[ProgramCapabilityRequirement, ...]:
    if not isinstance(value, tuple):
        raise TypeError("capability_requirements must be a tuple")
    unique: list[ProgramCapabilityRequirement] = []
    for requirement in value:
        if not isinstance(requirement, ProgramCapabilityRequirement):
            raise TypeError(
                "capability_requirements must contain "
                "ProgramCapabilityRequirement values"
            )
        if requirement not in unique:
            unique.append(requirement)

    ordered = tuple(sorted(unique, key=_capability_sort_key))
    keys: set[tuple[int, str, str, str, str, int, int]] = set()
    for requirement in ordered:
        key = _capability_sort_key(requirement)
        if key in keys:
            raise ValueError(
                "capability requirements with one canonical key must be exact"
            )
        keys.add(key)
    return ordered


def _issue_sort_key(
    issue: ProgramEvaluationIssue,
) -> tuple[str, str, str, tuple[EntityId, ...]]:
    return (
        issue.path,
        issue.code.value,
        "" if issue.entity_id is None else issue.entity_id,
        issue.related_entity_ids,
    )


def _canonical_issues(value: object) -> tuple[ProgramEvaluationIssue, ...]:
    if not isinstance(value, tuple):
        raise TypeError("issues must be a tuple")
    unique: list[ProgramEvaluationIssue] = []
    for issue in value:
        if not isinstance(issue, ProgramEvaluationIssue):
            raise TypeError("issues must contain ProgramEvaluationIssue values")
        if issue not in unique:
            unique.append(issue)

    ordered = tuple(sorted(unique, key=_issue_sort_key))
    keys: set[tuple[str, str, str, tuple[EntityId, ...]]] = set()
    for issue in ordered:
        key = _issue_sort_key(issue)
        if key in keys:
            raise ValueError("issues with one canonical key must be exact")
        keys.add(key)
    return ordered


def _require_result_inputs(
    correlation: object,
    query: object,
) -> ProgramEvaluationQuery:
    if not isinstance(correlation, ProgramInputCorrelation):
        raise TypeError("correlation must be a ProgramInputCorrelation")
    if not isinstance(query, (FullProgramQuery, ProgramTimeQuery, ProgramRangeRequest)):
        raise TypeError("query must be a ProgramEvaluationQuery")
    return query


def _validate_success_semantics(
    query: ProgramEvaluationQuery,
    semantics: object,
) -> ProgramSemantics:
    if isinstance(query, FullProgramQuery):
        if not isinstance(semantics, ProgramFullSemantics):
            raise ValueError("FULL query requires ProgramFullSemantics")
        return semantics
    if isinstance(query, ProgramTimeQuery):
        if not isinstance(semantics, ProgramInstantSemantics):
            raise ValueError("TIME query requires ProgramInstantSemantics")
        if semantics.at != query.at:
            raise ValueError("instant semantics at must equal query at")
        return semantics
    if not isinstance(semantics, ProgramRangeSemantics):
        raise ValueError("RANGE query requires ProgramRangeSemantics")
    if (
        semantics.requested_range.start != query.start
        or semantics.requested_range.duration != query.duration
    ):
        raise ValueError("range semantics must equal the exact range query")
    return semantics


@dataclass(frozen=True, slots=True)
class ProgramEvaluationSuccess:
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    semantics: ProgramSemantics
    source_dependencies: tuple[ProgramSourceDependency, ...]
    capability_requirements: tuple[ProgramCapabilityRequirement, ...]
    issues: tuple[ProgramEvaluationIssue, ...] = ()
    status: ProgramEvaluationStatus = field(
        init=False,
        default=ProgramEvaluationStatus.SUCCESS,
    )

    def __post_init__(self) -> None:
        query = _require_result_inputs(self.correlation, self.query)
        _validate_success_semantics(query, self.semantics)
        source_dependencies = _canonical_source_dependencies(
            self.source_dependencies
        )
        capability_requirements = _canonical_capability_requirements(
            self.capability_requirements
        )
        if not isinstance(self.issues, tuple):
            raise TypeError("issues must be a tuple")
        if self.issues:
            raise ValueError("successful Program evaluation cannot contain issues")
        object.__setattr__(
            self,
            "source_dependencies",
            source_dependencies,
        )
        object.__setattr__(
            self,
            "capability_requirements",
            capability_requirements,
        )


def _validate_failure_issues(
    value: object,
    *,
    code_type: type[ProgramInvalidCode]
    | type[ProgramUnsupportedCode]
    | type[ProgramUnknownCode],
) -> tuple[ProgramEvaluationIssue, ...]:
    issues = _canonical_issues(value)
    if not issues:
        raise ValueError("failed Program evaluation requires at least one issue")
    if any(not isinstance(issue.code, code_type) for issue in issues):
        raise ValueError("failure issues must belong to the result code family")
    return issues


@dataclass(frozen=True, slots=True)
class ProgramEvaluationInvalid:
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    issues: tuple[ProgramEvaluationIssue, ...]
    semantics: None = field(init=False, default=None)
    source_dependencies: tuple[ProgramSourceDependency, ...] = field(
        init=False,
        default=(),
    )
    capability_requirements: tuple[ProgramCapabilityRequirement, ...] = field(
        init=False,
        default=(),
    )
    status: ProgramEvaluationStatus = field(
        init=False,
        default=ProgramEvaluationStatus.INVALID,
    )

    def __post_init__(self) -> None:
        _require_result_inputs(self.correlation, self.query)
        issues = _validate_failure_issues(
            self.issues,
            code_type=ProgramInvalidCode,
        )
        object.__setattr__(self, "issues", issues)


@dataclass(frozen=True, slots=True)
class ProgramEvaluationUnsupported:
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    issues: tuple[ProgramEvaluationIssue, ...]
    semantics: None = field(init=False, default=None)
    source_dependencies: tuple[ProgramSourceDependency, ...] = field(
        init=False,
        default=(),
    )
    capability_requirements: tuple[ProgramCapabilityRequirement, ...] = field(
        init=False,
        default=(),
    )
    status: ProgramEvaluationStatus = field(
        init=False,
        default=ProgramEvaluationStatus.UNSUPPORTED,
    )

    def __post_init__(self) -> None:
        _require_result_inputs(self.correlation, self.query)
        issues = _validate_failure_issues(
            self.issues,
            code_type=ProgramUnsupportedCode,
        )
        object.__setattr__(self, "issues", issues)


@dataclass(frozen=True, slots=True)
class ProgramEvaluationUnknown:
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    issues: tuple[ProgramEvaluationIssue, ...]
    semantics: None = field(init=False, default=None)
    source_dependencies: tuple[ProgramSourceDependency, ...] = field(
        init=False,
        default=(),
    )
    capability_requirements: tuple[ProgramCapabilityRequirement, ...] = field(
        init=False,
        default=(),
    )
    status: ProgramEvaluationStatus = field(
        init=False,
        default=ProgramEvaluationStatus.UNKNOWN,
    )

    def __post_init__(self) -> None:
        _require_result_inputs(self.correlation, self.query)
        issues = _validate_failure_issues(
            self.issues,
            code_type=ProgramUnknownCode,
        )
        object.__setattr__(self, "issues", issues)


ProgramEvaluationResult: TypeAlias = (
    ProgramEvaluationSuccess
    | ProgramEvaluationInvalid
    | ProgramEvaluationUnsupported
    | ProgramEvaluationUnknown
)
