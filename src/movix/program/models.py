from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from fractions import Fraction
from typing import Final, TypeAlias

from movix.core._project_snapshot import (
    ProjectSemanticSnapshot,
)
from movix.core import (
    AnimationResource,
    AnimationStickerObject,
    AudioElementEffects,
    AudioFadeEnvelope,
    AudioLimiter,
    CaptionLanguage,
    CaptionStyle,
    ClipBlendMode,
    ClipColorAdjustments,
    ClipCreativeLut,
    ClipEffect,
    ClipTransform,
    ConformPolicy,
    ContainerStreamBinding,
    EntityId,
    FrameRate,
    GraphicObject,
    GraphicsFade,
    GraphicsItem,
    GraphicsKind,
    LocalSemanticMediaTarget,
    LowerThirdObject,
    TitleObject,
    ProgramCanvas,
    ProjectSemanticSnapshot,
    StreamKind,
    Time,
    TimeRange,
    TransitionColor,
    VideoColorInterpretation,
    animation_source_frame,
    graphics_fade_alpha,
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
    MATCH_EXPECTED_MEDIA_BASELINE = "match_expected_media_baseline"


class ProgramCapabilityKind(str, Enum):
    VIDEO_DECODE_EXACT_STREAM = "video_decode_exact_stream"
    VIDEO_SAMPLE_CONFORM = "video_sample_conform"
    VIDEO_DISPLAY_TRANSFORM = "video_display_transform"
    VIDEO_CLIP_TRANSFORM = "video_clip_transform"
    VIDEO_LAYER_COMPOSITE = "video_layer_composite"
    VIDEO_TRANSITION = "video_transition"
    VIDEO_EFFECT_STACK = "video_effect_stack"
    VIDEO_CLIP_COLOR_GRADE = "video_clip_color_grade"
    VIDEO_CLIP_CREATIVE_LUT = "video_clip_creative_lut"
    BLACK_CANVAS_BACKGROUND = "black_canvas_background"
    VIDEO_HARD_CUT = "video_hard_cut"
    AUDIO_DECODE_EXACT_STREAM = "audio_decode_exact_stream"
    AUDIO_CONTRIBUTION_MIX = "audio_contribution_mix"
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
    project_snapshot: ProjectSemanticSnapshot | ProjectSemanticSnapshot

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
        if not isinstance(
            self.project_snapshot,
            (ProjectSemanticSnapshot, ProjectSemanticSnapshot),
        ):
            raise TypeError(
                "project_snapshot must be a Core semantic snapshot"
            )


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
    """Program-owned canvas geometry intent (Program §11).

    Program expresses only the canvas geometry (its persistent raster and pixel
    aspect) plus the fixed background/alignment intent. It no longer carries an
    automatic source-fit mode: each layer's centering and placement is owned by
    the Clip ``ClipTransform``. Pixel composition itself is a consumer concern,
    not a Program one.
    """

    canvas: ProgramCanvas
    alignment: ProgramAlignment
    background: ProgramBackground

    def __post_init__(self) -> None:
        if not isinstance(self.canvas, ProgramCanvas):
            raise TypeError("canvas must be a ProgramCanvas")
        if not isinstance(self.alignment, ProgramAlignment):
            raise TypeError("alignment must be a ProgramAlignment")
        if self.alignment is not ProgramAlignment.CENTER:
            raise ValueError("alignment must be ProgramAlignment.CENTER")
        if not isinstance(self.background, ProgramBackground):
            raise TypeError("background must be a ProgramBackground")
        if self.background is not ProgramBackground.BLACK:
            raise ValueError("background must be ProgramBackground.BLACK")


@dataclass(frozen=True, slots=True)
class ProgramHeader:
    semantics_version: str
    program_start: Time
    content_end: Time
    eos: Time
    edit_rate: FrameRate
    canvas_intent: ProgramCanvasIntent
    audio_limiter: AudioLimiter = AudioLimiter()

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
        if not isinstance(self.audio_limiter, AudioLimiter):
            raise TypeError("audio_limiter must be an AudioLimiter")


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


def _require_transition_fields(
    transition_id: object,
    mix_weight: object,
    fade_color: object,
    *,
    field_name: str,
) -> None:
    if transition_id is not None:
        _require_entity_id(transition_id, field_name=f"{field_name}.transition_id")
    if not isinstance(mix_weight, Fraction) or isinstance(mix_weight, bool):
        raise TypeError(f"{field_name}.mix_weight must be an exact Fraction")
    if mix_weight < 0 or mix_weight > 1:
        raise ValueError(f"{field_name}.mix_weight must be within [0, 1]")
    if fade_color is not None and not isinstance(fade_color, TransitionColor):
        raise TypeError(
            f"{field_name}.fade_color must be a TransitionColor or None"
        )


def _require_effects(value: object, *, field_name: str) -> None:
    """Validate one layer's enabled effect stack projection.

    Program carries only the *enabled* entries: a persistently disabled effect
    is preserved by Core but contributes nothing to the Program picture. Every
    carried entry must be a Core ClipEffect and no identity may repeat, so the
    ordered stack is unambiguous and cannot be substituted by list position.
    """

    if not isinstance(value, tuple):
        raise TypeError(f"{field_name} must be a tuple")
    seen: set[str] = set()
    for effect in value:
        if not isinstance(effect, ClipEffect):
            raise TypeError(f"{field_name} must contain ClipEffect values")
        if not effect.enabled:
            raise ValueError(
                f"{field_name} must not carry a disabled effect entry"
            )
        if effect.id in seen:
            raise ValueError(f"{field_name} effect identities must be unique")
        seen.add(effect.id)


def _require_blend_mode(value: object, *, field_name: str) -> ClipBlendMode:
    if not isinstance(value, ClipBlendMode):
        raise TypeError(
            f"{field_name} must be a supported ClipBlendMode"
        )
    return value


def _require_speed(value: object, *, field_name: str) -> Fraction:
    """Require the exact positive constant speed of one Program contribution."""

    if not isinstance(value, Fraction) or isinstance(value, bool):
        raise TypeError(f"{field_name} must be an exact Fraction")
    if value <= 0:
        raise ValueError(f"{field_name} must be greater than zero")
    return value


def _require_opacity(value: object, *, field_name: str) -> Fraction:
    if not isinstance(value, Fraction) or isinstance(value, bool):
        raise TypeError(f"{field_name} must be an exact Fraction")
    if value < 0 or value > 1:
        raise ValueError(f"{field_name} must be within [0, 1]")
    return value


@dataclass(frozen=True, slots=True)
class ProgramVideoLayer:
    """One ordered video layer at a Program segment (Contract §6.1).

    Layers are ordered bottom-to-top by ``(track index, element index)``. Each
    layer carries its Clip-local static compositing parameters exactly as Core
    owns them; Program never reinterprets or bakes them into pixels.
    """

    track_id: EntityId
    clip_id: EntityId
    element_id: EntityId
    source: ProgramSourceKey
    timeline_range: TimeRange
    source_range: TimeRange
    conform: ConformPolicy
    transform: ClipTransform
    opacity: Fraction
    blend_mode: ClipBlendMode
    effects: tuple[ClipEffect, ...] = ()
    color: ClipColorAdjustments = ClipColorAdjustments()
    lut: ClipCreativeLut | None = None
    transition_id: EntityId | None = None
    mix_weight: Fraction = Fraction(1)
    fade_color: TransitionColor | None = None
    speed: Fraction = Fraction(1)
    hold: bool = False

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.element_id, field_name="element_id")
        _require_source_key(
            self.source,
            field_name="source",
            kind=StreamKind.VIDEO,
        )
        _require_effects(self.effects, field_name="effects")
        timeline_range = _require_time_range(
            self.timeline_range,
            field_name="timeline_range",
        )
        source_range = _require_time_range(
            self.source_range,
            field_name="source_range",
        )
        speed = _require_speed(self.speed, field_name="speed")
        if not isinstance(self.hold, bool):
            raise TypeError("hold must be a bool")
        if self.hold:
            # A freeze holds one source frame for the whole program window.
            pass
        elif (
            Time.seconds(timeline_range.duration.to_fraction() * speed)
            != source_range.duration
        ):
            raise ValueError(
                "video source_range must equal timeline_range scaled by speed"
            )
        _require_conform(self.conform, field_name="conform")
        _require_effects(self.effects, field_name="effects")
        if not isinstance(self.color, ClipColorAdjustments):
            raise TypeError("color must be a ClipColorAdjustments")
        if self.lut is not None and not isinstance(self.lut, ClipCreativeLut):
            raise TypeError("lut must be a ClipCreativeLut or None")
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("transform must be a ClipTransform")
        _require_opacity(self.opacity, field_name="opacity")
        _require_blend_mode(self.blend_mode, field_name="blend_mode")
        _require_transition_fields(
            self.transition_id,
            self.mix_weight,
            self.fade_color,
            field_name="ProgramVideoLayer",
        )


@dataclass(frozen=True, slots=True)
class ProgramCaptionLayer:
    """One main-Caption-Track cue visible over a Program frame.

    Program owns the caption time and main-Track visibility: zero or one cue of
    the explicitly selected main Caption Track is visible at any Program frame.
    The layer carries the cue text and the track's unified style exactly as Core
    owns them; it carries no glyph, layout or pixel result, so Preview and
    Export must use the same shared text renderer.

    frame_time is the floor edit frame of an instant query and None for a
    segment/range/plan span.
    """

    track_id: EntityId
    cue_id: EntityId
    language: CaptionLanguage
    text: str
    style: CaptionStyle
    timeline_range: TimeRange
    frame_time: Time | None = None

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.cue_id, field_name="cue_id")
        if not isinstance(self.language, CaptionLanguage):
            raise TypeError("language must be a CaptionLanguage")
        if not isinstance(self.style, CaptionStyle):
            raise TypeError("style must be a CaptionStyle")
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("caption text must be a non-empty string")
        _require_time_range(self.timeline_range, field_name="timeline_range")
        _require_optional_time(self.frame_time, field_name="frame_time")


@dataclass(frozen=True, slots=True)
class ProgramGraphicsLayer:
    """One Title / Lower Third / Graphic visible over a Program frame.

    Program owns the object time and the stacking position; the layer carries the
    persistent Core object (text, style, background and own Fade) exactly as Core
    owns it and no glyph, layout or pixel result. Preview and Export must resolve
    the same frame through the one shared graphics stage and the same
    :func:`movix.core.graphics_fade_alpha` policy.

    ``timeline_range`` is always the object's own persistent range -- never a
    clipped span -- so the Fade ramp is measured from the real object edges. A
    range/full layer only promises that the range overlaps the observed interval.
    ``track_index`` is the visible Timeline order: lower index paints first.
    """

    track_id: EntityId
    track_index: int
    object_id: EntityId
    kind: GraphicsKind
    timeline_range: TimeRange
    graphics: GraphicsItem
    frame_time: Time | None = None
    animation_resource: AnimationResource | None = None

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        if (
            isinstance(self.track_index, bool)
            or not isinstance(self.track_index, int)
            or self.track_index < 0
        ):
            raise ValueError("track_index must be a non-negative integer")
        _require_entity_id(self.object_id, field_name="object_id")
        if not isinstance(self.kind, GraphicsKind):
            raise TypeError("kind must be a GraphicsKind")
        _require_time_range(self.timeline_range, field_name="timeline_range")
        if not isinstance(
            self.graphics,
            (
                TitleObject,
                LowerThirdObject,
                GraphicObject,
                AnimationStickerObject,
            ),
        ):
            raise TypeError("graphics must be a graphics object value")
        if isinstance(self.graphics, AnimationStickerObject):
            if (
                not isinstance(self.animation_resource, AnimationResource)
                or self.animation_resource.id != self.graphics.resource_id
            ):
                raise ValueError(
                    "an animation sticker layer requires its resolved "
                    "resource value"
                )
        elif self.animation_resource is not None:
            raise ValueError(
                "only an animation sticker layer carries an animation resource"
            )
        if self.graphics.id != self.object_id:
            raise ValueError("graphics object identity must match object_id")
        if self.graphics.kind is not self.kind:
            raise ValueError("kind must match the graphics object kind")
        if self.graphics.timeline_range != self.timeline_range:
            raise ValueError(
                "timeline_range must equal the graphics object range"
            )
        _require_optional_time(self.frame_time, field_name="frame_time")

    def alpha_at(self, at: Time) -> Fraction:
        """Return the exact Fade alpha of this object at one program time."""

        return graphics_fade_alpha(self.timeline_range, self.graphics.fade, at)

    def animation_frame_at(self, at: Time) -> int | None:
        """Return the animation-local frame this layer shows at one time.

        The mapping itself is Core's single policy; Program only forwards the
        persisted playback policy, the resource facts and this object's own
        persistent range, so Preview and Export cannot diverge on speed,
        looping or clamping.
        """

        if not isinstance(self.graphics, AnimationStickerObject):
            return None
        resource = self.animation_resource
        if not isinstance(resource, AnimationResource):
            return None
        return animation_source_frame(
            frame_count=resource.frame_count,
            frame_rate=resource.frame_rate,
            playback=self.graphics.playback,
            timeline_range=self.timeline_range,
            at=at,
        )

    def reveal_elapsed_at(self, at: Time) -> Time | None:
        """Return this object's per-character reveal elapsed time, or ``None``.

        The reveal is measured from the object's own persistent start and only
        exists when the object owns a ``text_animation``. Preview and Export
        both read this one value instead of computing their own offset, so the
        shared text stage resolves the same frame to the same reveal progress.
        """

        animation = getattr(self.graphics, "text_animation", None)
        if animation is None:
            return None
        elapsed = at - self.timeline_range.start
        if elapsed < Time.zero():
            return Time.zero()
        return elapsed


@dataclass(frozen=True, slots=True)
class ProgramAudioSpan:
    track_id: EntityId
    clip_id: EntityId
    element_id: EntityId
    source: ProgramSourceKey
    timeline_range: TimeRange
    source_range: TimeRange
    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None
    fade: AudioFadeEnvelope | None = None
    speed: Fraction = Fraction(1)
    effects: AudioElementEffects | None = None

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.element_id, field_name="element_id")
        _require_source_key(
            self.source,
            field_name="source",
            kind=StreamKind.AUDIO,
        )
        timeline_range = _require_time_range(
            self.timeline_range,
            field_name="timeline_range",
        )
        source_range = _require_time_range(
            self.source_range,
            field_name="source_range",
        )
        speed = _require_speed(self.speed, field_name="speed")
        if (
            Time.seconds(timeline_range.duration.to_fraction() * speed)
            != source_range.duration
        ):
            raise ValueError(
                "audio source_range must equal timeline_range scaled by speed"
            )
        if self.fade is not None and not isinstance(
            self.fade, AudioFadeEnvelope
        ):
            raise TypeError("fade must be a AudioFadeEnvelope or None")
        if self.effects is not None and not isinstance(
            self.effects, AudioElementEffects
        ):
            raise TypeError("effects must be AudioElementEffects or None")


@dataclass(frozen=True, slots=True)
class ProgramSegment:
    timeline_range: TimeRange
    content_kind: ProgramContentKind
    video_layers: tuple[ProgramVideoLayer, ...]
    audio_contributions: tuple[ProgramAudioSpan, ...]

    def __post_init__(self) -> None:
        timeline_range = _require_time_range(
            self.timeline_range,
            field_name="timeline_range",
        )
        if not isinstance(self.content_kind, ProgramContentKind):
            raise TypeError("content_kind must be a ProgramContentKind")
        if not isinstance(self.video_layers, tuple):
            raise TypeError("video_layers must be a tuple")
        if any(
            not isinstance(layer, ProgramVideoLayer)
            for layer in self.video_layers
        ):
            raise TypeError(
                "video_layers must contain ProgramVideoLayer values"
            )
        if not isinstance(self.audio_contributions, tuple):
            raise TypeError("audio_contributions must be a tuple")
        if any(
            not isinstance(contribution, ProgramAudioSpan)
            for contribution in self.audio_contributions
        ):
            raise TypeError(
                "audio_contributions must contain ProgramAudioSpan values"
            )

        for layer in self.video_layers:
            if layer.timeline_range != timeline_range:
                raise ValueError(
                    "video layer timeline_range must equal segment timeline_range"
                )
        for contribution in self.audio_contributions:
            if contribution.timeline_range != timeline_range:
                raise ValueError(
                    "audio contribution timeline_range must equal segment "
                    "timeline_range"
                )

        expected_kind = (
            ProgramContentKind.VIDEO_AUDIO
            if self.video_layers and self.audio_contributions
            else ProgramContentKind.VIDEO_ONLY
            if self.video_layers
            else ProgramContentKind.AUDIO_ONLY
            if self.audio_contributions
            else ProgramContentKind.GAP
        )
        if self.content_kind is not expected_kind:
            raise ValueError(
                "content_kind must match the optional video layers and audio "
                "contributions"
            )


@dataclass(frozen=True, slots=True)
class ProgramInstantVideo:
    track_id: EntityId
    clip_id: EntityId
    element_id: EntityId
    source: ProgramSourceKey
    frame_time: Time
    source_time: Time
    sample_time: Time
    source_frame: int | None
    conform: ConformPolicy
    transform: ClipTransform
    opacity: Fraction
    blend_mode: ClipBlendMode
    effects: tuple[ClipEffect, ...] = ()
    color: ClipColorAdjustments = ClipColorAdjustments()
    lut: ClipCreativeLut | None = None
    transition_id: EntityId | None = None
    mix_weight: Fraction = Fraction(1)
    fade_color: TransitionColor | None = None

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.element_id, field_name="element_id")
        _require_source_key(
            self.source,
            field_name="source",
            kind=StreamKind.VIDEO,
        )
        if not isinstance(self.color, ClipColorAdjustments):
            raise TypeError("color must be a ClipColorAdjustments")
        if self.lut is not None and not isinstance(self.lut, ClipCreativeLut):
            raise TypeError("lut must be a ClipCreativeLut or None")
        _require_transition_fields(
            self.transition_id,
            self.mix_weight,
            self.fade_color,
            field_name="ProgramInstantVideo",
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
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("transform must be a ClipTransform")
        _require_opacity(self.opacity, field_name="opacity")
        _require_blend_mode(self.blend_mode, field_name="blend_mode")


@dataclass(frozen=True, slots=True)
class ProgramInstantAudio:
    track_id: EntityId
    clip_id: EntityId
    element_id: EntityId
    source: ProgramSourceKey
    program_time: Time
    source_time: Time
    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None
    fade: AudioFadeEnvelope | None = None
    effects: AudioElementEffects | None = None

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.element_id, field_name="element_id")
        _require_source_key(
            self.source,
            field_name="source",
            kind=StreamKind.AUDIO,
        )
        _require_non_negative_time(self.program_time, field_name="program_time")
        _require_non_negative_time(self.source_time, field_name="source_time")
        if self.fade is not None and not isinstance(
            self.fade, AudioFadeEnvelope
        ):
            raise TypeError("fade must be a AudioFadeEnvelope or None")
        if self.effects is not None and not isinstance(
            self.effects, AudioElementEffects
        ):
            raise TypeError("effects must be AudioElementEffects or None")

    def fade_gain_at(self, at: Time) -> Fraction:
        """Return the exact linear fade gain of this contribution at ``at``."""

        if self.fade is None:
            return Fraction(1)
        return self.fade.gain_at(at)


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
    video_layers: tuple[ProgramInstantVideo, ...]
    audio_contributions: tuple[ProgramInstantAudio, ...]
    caption_layer: ProgramCaptionLayer | None = None
    graphics_layers: tuple[ProgramGraphicsLayer, ...] = ()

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
        if not isinstance(self.video_layers, tuple):
            raise TypeError("video_layers must be a tuple")
        if any(
            not isinstance(layer, ProgramInstantVideo)
            for layer in self.video_layers
        ):
            raise TypeError(
                "video_layers must contain ProgramInstantVideo values"
            )
        if not isinstance(self.audio_contributions, tuple):
            raise TypeError("audio_contributions must be a tuple")
        if any(
            not isinstance(contribution, ProgramInstantAudio)
            for contribution in self.audio_contributions
        ):
            raise TypeError(
                "audio_contributions must contain ProgramInstantAudio values"
            )
        for contribution in self.audio_contributions:
            if contribution.program_time != at:
                raise ValueError(
                    "instant audio contribution program_time must equal at"
                )
        if not isinstance(self.graphics_layers, tuple) or any(
            not isinstance(layer, ProgramGraphicsLayer)
            for layer in self.graphics_layers
        ):
            raise TypeError(
                "graphics_layers must contain ProgramGraphicsLayer values"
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
            if (
                self.content_kind is not None
                or self.video_layers
                or self.audio_contributions
                or self.caption_layer is not None
                or self.graphics_layers
            ):
                raise ValueError(
                    "EMPTY/EOS/AFTER_EOS must not retain Program content"
                )
            return

        if self.state is ProgramTimeState.GAP:
            if self.content_kind is not ProgramContentKind.GAP:
                raise ValueError("GAP state requires GAP content_kind")
            if self.video_layers:
                raise ValueError("GAP state must not contain video layers")
            if self.audio_contributions:
                raise ValueError("GAP state must not contain audio contributions")
            return

        expected_kind = (
            ProgramContentKind.VIDEO_AUDIO
            if self.video_layers and self.audio_contributions
            else ProgramContentKind.VIDEO_ONLY
            if self.video_layers
            else ProgramContentKind.AUDIO_ONLY
            if self.audio_contributions
            else ProgramContentKind.GAP
        )
        if self.content_kind is not expected_kind:
            raise ValueError(
                "content_kind must match the optional video layers and audio "
                "contributions"
            )
        if self.content_kind is ProgramContentKind.GAP:
            raise ValueError("CONTENT state cannot represent an empty interval")

        expected_frame_time = _frame_time_at(at, self.header.edit_rate)
        for layer in self.video_layers:
            if layer.frame_time != expected_frame_time:
                raise ValueError(
                    "instant video frame_time must be floor(at * edit_rate) / "
                    "edit_rate"
                )
        if self.caption_layer is not None:
            if not isinstance(self.caption_layer, ProgramCaptionLayer):
                raise TypeError(
                    "caption_layer must be a ProgramCaptionLayer or None"
                )
            if self.caption_layer.frame_time != expected_frame_time:
                raise ValueError(
                    "instant caption frame_time must be floor(at * edit_rate) "
                    "/ edit_rate"
                )
            if not self.caption_layer.timeline_range.contains(at):
                raise ValueError(
                    "instant caption cue must contain the queried Program time"
                )
        _validate_instant_graphics_layers(
            self.graphics_layers,
            at=at,
            expected_frame_time=expected_frame_time,
        )


def _validate_instant_graphics_layers(
    value: tuple["ProgramGraphicsLayer", ...],
    *,
    at: Time,
    expected_frame_time: Time,
) -> None:
    if not isinstance(value, tuple) or any(
        not isinstance(layer, ProgramGraphicsLayer) for layer in value
    ):
        raise TypeError(
            "graphics_layers must contain ProgramGraphicsLayer values"
        )
    previous_index = -1
    for layer in value:
        if layer.frame_time != expected_frame_time:
            raise ValueError(
                "instant graphics frame_time must be floor(at * edit_rate) / "
                "edit_rate"
            )
        if not layer.timeline_range.contains(at):
            raise ValueError(
                "instant graphics object must contain the queried Program time"
            )
        if layer.track_index < previous_index:
            raise ValueError(
                "instant graphics layers must follow the visible Track order"
            )
        previous_index = layer.track_index


def _require_graphics_layers(
    value: object,
    *,
    interval: TimeRange,
) -> tuple["ProgramGraphicsLayer", ...]:
    """Validate interval graphics layers without clipping their own ranges."""

    if not isinstance(value, tuple) or any(
        not isinstance(layer, ProgramGraphicsLayer) for layer in value
    ):
        raise TypeError(
            "graphics_layers must contain ProgramGraphicsLayer values"
        )
    previous_index = -1
    previous_key: tuple[int, Fraction, str] | None = None
    for layer in value:
        if not layer.timeline_range.overlaps(interval):
            raise ValueError(
                "graphics layer range must overlap the Program interval"
            )
        if layer.frame_time is not None:
            raise ValueError("interval graphics layers carry no frame_time")
        if layer.track_index < previous_index:
            raise ValueError(
                "graphics layers must follow the visible Track order"
            )
        previous_index = layer.track_index
        key = (
            layer.track_index,
            layer.timeline_range.start.to_fraction(),
            layer.object_id,
        )
        if previous_key is not None and key < previous_key:
            raise ValueError(
                "graphics layers must be ordered by Track and program time"
            )
        previous_key = key
    return value


def _require_caption_layers(
    value: object,
    *,
    start: Time,
    end: Time,
) -> tuple[ProgramCaptionLayer, ...]:
    if not isinstance(value, tuple):
        raise TypeError("caption_layers must be a tuple")
    if any(not isinstance(layer, ProgramCaptionLayer) for layer in value):
        raise TypeError(
            "caption_layers must contain ProgramCaptionLayer values"
        )
    expected_start = start
    for layer in value:
        if layer.timeline_range.start < start or layer.timeline_range.end > end:
            raise ValueError(
                "caption layer range must stay inside the Program interval"
            )
        if layer.timeline_range.start < expected_start:
            raise ValueError(
                "caption layers must be ordered and must not overlap"
            )
        expected_start = layer.timeline_range.end
    return value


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
    caption_layers: tuple[ProgramCaptionLayer, ...] = ()
    graphics_layers: tuple[ProgramGraphicsLayer, ...] = ()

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
            if self.caption_layers:
                raise ValueError("empty full semantics cannot carry captions")
            if self.graphics_layers:
                raise ValueError("empty full semantics cannot carry graphics")
            return

        if self.is_empty:
            raise ValueError("non-empty full semantics require is_empty=False")
        _validate_segment_partition(
            segments,
            start=Time.zero(),
            end=self.header.eos,
        )
        object.__setattr__(
            self,
            "caption_layers",
            _require_caption_layers(
                self.caption_layers,
                start=Time.zero(),
                end=self.header.eos,
            ),
        )
        object.__setattr__(
            self,
            "graphics_layers",
            _require_graphics_layers(
                self.graphics_layers,
                interval=TimeRange(Time.zero(), self.header.eos),
            ),
        )


@dataclass(frozen=True, slots=True)
class ProgramRangeSemantics:
    header: ProgramHeader
    requested_range: TimeRange
    segments: tuple[ProgramSegment, ...]
    caption_layers: tuple[ProgramCaptionLayer, ...] = ()
    graphics_layers: tuple[ProgramGraphicsLayer, ...] = ()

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
        object.__setattr__(
            self,
            "caption_layers",
            _require_caption_layers(
                self.caption_layers,
                start=requested_range.start,
                end=requested_range.end,
            ),
        )
        object.__setattr__(
            self,
            "graphics_layers",
            _require_graphics_layers(
                self.graphics_layers,
                interval=requested_range,
            ),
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
    semantic_media_target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding | None
    presentation_offset: Time
    declared_duration: Time | None
    frame_rate_mode: VideoFrameRateMode | None
    frame_rate: FrameRate | None
    declared_sample_rate: int | None
    display_transform: VideoDisplayTransform | None
    media_revision_constraint: ProgramMediaRevisionConstraint
    required_facts: tuple[ProgramResourceFact, ...]
    color_interpretation: VideoColorInterpretation | None

    def __post_init__(self) -> None:
        if not isinstance(self.source, ProgramSourceKey):
            raise TypeError("source must be a ProgramSourceKey")
        if self.color_interpretation is not None:
            if not isinstance(
                self.color_interpretation, VideoColorInterpretation
            ):
                raise TypeError(
                    "color_interpretation must be a "
                    "VideoColorInterpretation or None"
                )
            if self.source.kind is not StreamKind.VIDEO:
                raise ValueError(
                    "audio sources cannot carry a color interpretation"
                )
            if (
                self.color_interpretation.asset_id != self.source.asset_id
                or self.color_interpretation.stream_id
                != self.source.stream_id
            ):
                raise ValueError(
                    "color_interpretation must bind the exact source Asset/Stream"
                )
        if not isinstance(self.semantic_media_target, LocalSemanticMediaTarget):
            raise TypeError(
                "semantic_media_target must be a LocalSemanticMediaTarget"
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
            is not ProgramMediaRevisionConstraint.MATCH_EXPECTED_MEDIA_BASELINE
        ):
            raise ValueError(
                "media_revision_constraint must be MATCH_EXPECTED_MEDIA_BASELINE"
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
    conform: ConformPolicy | None = None
    display_transform: VideoDisplayTransform | None = None
    transform: ClipTransform | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ProgramCapabilityKind):
            raise TypeError("kind must be a ProgramCapabilityKind")
        if self.source is not None and not isinstance(self.source, ProgramSourceKey):
            raise TypeError("source must be a ProgramSourceKey or None")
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
        if self.transform is not None and not isinstance(
            self.transform,
            ClipTransform,
        ):
            raise TypeError("transform must be a ClipTransform or None")

        if self.kind is ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM:
            self._require_video_source()
            self._require_absent("conform", "display_transform", "transform")
        elif self.kind is ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM:
            self._require_video_source()
            if self.conform is None:
                raise ValueError("video sample conform requires conform")
            self._require_absent("display_transform", "transform")
        elif self.kind is ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM:
            self._require_video_source()
            if self.display_transform is None:
                raise ValueError("video display transform requires transform")
            self._require_absent("conform", "transform")
        elif self.kind is ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM:
            self._require_video_source()
            if self.transform is None:
                raise ValueError("video clip transform requires transform")
            self._require_absent("conform", "display_transform")
        elif self.kind in (
            ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND,
            ProgramCapabilityKind.VIDEO_HARD_CUT,
            ProgramCapabilityKind.CANONICAL_SILENCE,
            ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE,
            ProgramCapabilityKind.VIDEO_TRANSITION,
            ProgramCapabilityKind.VIDEO_EFFECT_STACK,
            ProgramCapabilityKind.VIDEO_CLIP_COLOR_GRADE,
            ProgramCapabilityKind.VIDEO_CLIP_CREATIVE_LUT,
        ):
            self._require_absent(
                "source",
                "conform",
                "display_transform",
                "transform",
            )
        elif self.kind is ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM:
            self._require_audio_source()
            self._require_absent("conform", "display_transform", "transform")
        elif self.kind is ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX:
            self._require_absent(
                "source",
                "conform",
                "display_transform",
                "transform",
            )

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
    code: ProgramInvalidCode | ProgramUnknownCode
    path: str
    entity_id: EntityId | None = None
    at: Time | None = None
    time_range: TimeRange | None = None
    expected_id: EntityId | None = None
    actual_id: EntityId | None = None
    detected_content_kind: ProgramContentKind | None = None
    related_entity_ids: tuple[EntityId, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, (ProgramInvalidCode, ProgramUnknownCode)):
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
        if isinstance(self.code, ProgramUnknownCode):
            return frozenset(("entity_id", "related_entity_ids"))
        return frozenset()


_CAPABILITY_SORT_RANK = {
    ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM: 1,
    ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM: 2,
    ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM: 3,
    ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM: 4,
    ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE: 5,
    ProgramCapabilityKind.VIDEO_TRANSITION: 6,
    ProgramCapabilityKind.VIDEO_EFFECT_STACK: 7,
    ProgramCapabilityKind.VIDEO_CLIP_COLOR_GRADE: 8,
    ProgramCapabilityKind.VIDEO_CLIP_CREATIVE_LUT: 9,
    ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND: 10,
    ProgramCapabilityKind.VIDEO_HARD_CUT: 11,
    ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM: 12,
    ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX: 13,
    ProgramCapabilityKind.CANONICAL_SILENCE: 14,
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
) -> tuple[object, ...]:
    source = requirement.source
    display_transform = requirement.display_transform
    transform = requirement.transform
    if display_transform is None:
        display_key = (Fraction(-1), Fraction(-1))
    else:
        display_key = (
            Fraction(display_transform.rotation_degrees_cw),
            Fraction(int(display_transform.mirrored_horizontally)),
        )
    if transform is None:
        transform_key = (Fraction(-1),) * 5
    else:
        transform_key = (
            transform.position_x,
            transform.position_y,
            transform.scale,
            transform.rotation_degrees_cw,
            # The Clip-owned horizontal mirror is a fifth geometry fact: two
            # Clips that share a source and only differ by it are distinct
            # capability requirements, not one deduplicated entry.
            Fraction(int(transform.mirror_horizontal)),
        )
    return (
        _CAPABILITY_SORT_RANK[requirement.kind],
        "" if source is None else source.asset_id,
        "" if source is None else source.stream_id,
        display_key,
        "" if requirement.conform is None else requirement.conform.value,
        transform_key,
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
    keys: set[tuple[object, ...]] = set()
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
    code_type: type[ProgramInvalidCode] | type[ProgramUnknownCode],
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
    | ProgramEvaluationUnknown
)
