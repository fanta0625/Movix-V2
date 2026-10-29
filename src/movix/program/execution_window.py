"""Immutable bounded Program-time execution window.

`movix.program` owns the canonical Program semantics.  This module compiles
one `ProgramEvaluationSuccess` (FULL semantics) into a short, half-open,
bounded Program-time window that Preview/Export executors consume directly.
The window records the canonical video contribution (zero or one) and the
independent ordered 0..N audio contributions with exact source ranges, strict
stream bindings, Program/project identity, and the caller-supplied per-asset
media observation revision.

The window never reinterprets Track/Clip, never derives audio from video, and
never owns a scheduler, decoder, or transport.  It is runtime data only: it is
not Project JSON, history, or a persistent field.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from movix.core import (
    AudioElementEffects,
    AudioLimiter,
    ClipBlendMode,
    ClipColorAdjustments,
    ClipCreativeLut,
    ClipEffect,
    ClipTransform,
    ConformPolicy,
    ContainerStreamBinding,
    CoreError,
    EntityId,
    ErrorCode,
    FrameRate,
    LocalSemanticMediaTarget,
    Time,
    TimeRange,
    TransitionColor,
    VideoDisplayTransform,
)

from .models import (
    AudioFadeEnvelope,
    ProgramCanvasIntent,
    ProgramCaptionLayer,
    ProgramGraphicsLayer,
    ProgramEvaluationSuccess,
    ProgramFullSemantics,
    ProgramInputCorrelation,
    ProgramSourceDependency,
    ProgramSourceKey,
)


def _require_entity_id(value: object, *, field_name: str) -> EntityId:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty EntityId")
    return value


def _require_time(value: object, *, field_name: str) -> Time:
    if not isinstance(value, Time):
        raise TypeError(f"{field_name} must be a Time")
    return value


def _require_time_range(value: object, *, field_name: str) -> TimeRange:
    if not isinstance(value, TimeRange):
        raise TypeError(f"{field_name} must be a TimeRange")
    if value.start < Time.zero():
        raise ValueError(f"{field_name} start must not be negative")
    return value


def _require_revision(value: object, *, field_name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(
            f"{field_name} must be a non-bool non-negative integer or None"
        )
    return value


def _require_source_key(
    value: object,
    *,
    field_name: str,
    kind: str,
) -> ProgramSourceKey:
    if not isinstance(value, ProgramSourceKey):
        raise TypeError(f"{field_name} must be a ProgramSourceKey")
    if value.kind.value != kind:
        raise ValueError(f"{field_name} must identify a {kind.upper()} source")
    return value


def _require_binding(
    value: object,
    *,
    field_name: str,
    source: ProgramSourceKey,
) -> ContainerStreamBinding | None:
    if value is None:
        return None
    if not isinstance(value, ContainerStreamBinding):
        raise TypeError(f"{field_name} must be a ContainerStreamBinding or None")
    if value.kind is not source.kind:
        raise ValueError("binding kind must match the source kind")
    return value


def _canonical_source_revisions(
    value: Mapping[str, int] | None,
) -> dict[str, int]:
    """Freeze asset-id to media observation revision as a plain dict."""

    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError("source_revisions must be a mapping or None")
    revisions: dict[str, int] = {}
    for asset_id, revision in value.items():
        if not isinstance(asset_id, str) or not asset_id:
            raise TypeError("source_revisions keys must be non-empty asset ids")
        if (
            isinstance(revision, bool)
            or not isinstance(revision, int)
            or revision < 0
        ):
            raise ValueError(
                "source_revisions values must be non-bool non-negative integers"
            )
        revisions[asset_id] = revision
    return revisions


@dataclass(frozen=True, slots=True)
class ProgramExecutionWindowVideo:
    """One ordered video layer clipped to the window range."""

    track_id: EntityId
    clip_id: EntityId
    element_id: EntityId
    source: ProgramSourceKey
    timeline_range: TimeRange
    source_range: TimeRange
    conform: ConformPolicy
    frame_rate: FrameRate | None
    declared_duration: Time | None
    display_transform: VideoDisplayTransform
    transform: ClipTransform
    opacity: Fraction
    blend_mode: ClipBlendMode
    media_target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding | None
    media_revision: int | None
    effects: tuple[ClipEffect, ...] = ()
    color: ClipColorAdjustments = ClipColorAdjustments()
    lut: ClipCreativeLut | None = None
    transition_group: int | None = None
    mix_weight: Fraction = Fraction(1)
    fade_color: TransitionColor | None = None
    speed: Fraction = Fraction(1)
    hold: bool = False

    @staticmethod
    def _validated_speed(*, speed_value: object) -> Fraction:
        if not isinstance(speed_value, Fraction) or isinstance(
            speed_value, bool
        ):
            raise TypeError("speed must be an exact Fraction")
        if speed_value <= 0:
            raise ValueError("speed must be greater than zero")
        return speed_value

    def source_time_at(self, at: Time) -> Time:
        """Map a Program instant inside this layer onto its source instant."""

        if self.hold:
            return self.source_range.start
        return self.source_range.start + Time.seconds(
            (at - self.timeline_range.start).to_fraction() * self.speed
        )

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.element_id, field_name="element_id")
        _require_source_key(self.source, field_name="source", kind="video")
        timeline_range = _require_time_range(
            self.timeline_range,
            field_name="timeline_range",
        )
        source_range = _require_time_range(
            self.source_range,
            field_name="source_range",
        )
        speed = self._validated_speed(speed_value=self.speed)
        if not isinstance(self.hold, bool):
            raise TypeError("hold must be a bool")
        if not self.hold and (
            Time.seconds(timeline_range.duration.to_fraction() * speed)
            != source_range.duration
        ):
            raise ValueError(
                "video source_range must equal timeline_range scaled by speed"
            )
        if not isinstance(self.effects, tuple) or any(
            not isinstance(effect, ClipEffect) or not effect.enabled
            for effect in self.effects
        ):
            raise TypeError(
                "effects must be a tuple of enabled ClipEffect values"
            )
        if self.lut is not None and not isinstance(self.lut, ClipCreativeLut):
            raise TypeError("lut must be a ClipCreativeLut or None")
        if not isinstance(self.color, ClipColorAdjustments):
            raise TypeError("color must be a ClipColorAdjustments")
        if not isinstance(self.conform, ConformPolicy) or self.conform not in (
            ConformPolicy.NONE,
            ConformPolicy.NEAREST_FRAME,
        ):
            raise TypeError("conform must be a supported ConformPolicy")
        if self.frame_rate is not None and not isinstance(
            self.frame_rate,
            FrameRate,
        ):
            raise TypeError("frame_rate must be a FrameRate or None")
        if self.declared_duration is not None:
            declared = _require_time(
                self.declared_duration,
                field_name="declared_duration",
            )
            if declared <= Time.zero():
                raise ValueError("declared_duration must be greater than zero")
        if not isinstance(self.display_transform, VideoDisplayTransform):
            raise TypeError("display_transform must be a VideoDisplayTransform")
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("transform must be a ClipTransform")
        if (
            not isinstance(self.opacity, Fraction)
            or isinstance(self.opacity, bool)
            or self.opacity < 0
            or self.opacity > 1
        ):
            raise TypeError("opacity must be an exact Fraction within [0, 1]")
        if not isinstance(self.blend_mode, ClipBlendMode):
            raise TypeError("blend_mode must be a supported ClipBlendMode")
        if not isinstance(self.media_target, LocalSemanticMediaTarget):
            raise TypeError(
                "media_target must be a LocalSemanticMediaTarget"
            )
        _require_binding(
            self.binding,
            field_name="binding",
            source=self.source,
        )
        _require_revision(self.media_revision, field_name="media_revision")
        if self.transition_group is not None and (
            isinstance(self.transition_group, bool)
            or not isinstance(self.transition_group, int)
            or self.transition_group < 0
        ):
            raise ValueError(
                "transition_group must be a non-negative integer or None"
            )
        if (
            not isinstance(self.mix_weight, Fraction)
            or isinstance(self.mix_weight, bool)
            or not 0 <= self.mix_weight <= 1
        ):
            raise ValueError("mix_weight must be an exact Fraction within [0, 1]")
        if self.fade_color is not None and not isinstance(
            self.fade_color, TransitionColor
        ):
            raise TypeError("fade_color must be a TransitionColor or None")
        if self.transition_group is None and (
            self.mix_weight != Fraction(1) or self.fade_color is not None
        ):
            raise ValueError(
                "transition parameters require a transition_group"
            )


@dataclass(frozen=True, slots=True)
class ProgramExecutionWindowVideoSample:
    """One resolved exact video sample demand inside a window."""

    video: ProgramExecutionWindowVideo
    program_time: Time
    source_time: Time
    sample_time: Time
    source_frame: int | None

    def __post_init__(self) -> None:
        if not isinstance(self.video, ProgramExecutionWindowVideo):
            raise TypeError("video must be a ProgramExecutionWindowVideo")
        program_time = _require_time(self.program_time, field_name="program_time")
        source_time = _require_time(self.source_time, field_name="source_time")
        _require_time(self.sample_time, field_name="sample_time")
        if not self.video.timeline_range.contains(program_time):
            raise ValueError("program_time must be inside the video range")
        if self.source_frame is not None and (
            isinstance(self.source_frame, bool)
            or not isinstance(self.source_frame, int)
            or self.source_frame < 0
        ):
            raise ValueError(
                "source_frame must be a non-bool non-negative integer or None"
            )
        if (
            self.video.conform is ConformPolicy.NONE
            and not self.video.hold
            and self.video.speed == 1
            and self.sample_time != source_time
        ):
            raise ValueError("conform NONE requires sample_time == source_time")


@dataclass(frozen=True, slots=True)
class ProgramExecutionWindowAudio:
    """One canonical audio contribution inside a window audio segment."""

    track_id: EntityId
    clip_id: EntityId
    element_id: EntityId
    source: ProgramSourceKey
    source_range: TimeRange
    media_target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding | None
    media_revision: int | None
    presentation_offset: Time
    sample_rate: int | None
    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None
    fade: AudioFadeEnvelope | None = None
    speed: Fraction = Fraction(1)
    effects: AudioElementEffects | None = None

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.element_id, field_name="element_id")
        _require_source_key(self.source, field_name="source", kind="audio")
        if not isinstance(self.speed, Fraction) or isinstance(self.speed, bool):
            raise TypeError("speed must be an exact Fraction")
        if self.speed <= 0:
            raise ValueError("speed must be greater than zero")
        _require_time_range(self.source_range, field_name="source_range")
        if not isinstance(self.media_target, LocalSemanticMediaTarget):
            raise TypeError(
                "media_target must be a LocalSemanticMediaTarget"
            )
        _require_binding(
            self.binding,
            field_name="binding",
            source=self.source,
        )
        _require_revision(self.media_revision, field_name="media_revision")
        presentation_offset = _require_time(
            self.presentation_offset,
            field_name="presentation_offset",
        )
        if presentation_offset < Time.zero():
            raise ValueError("presentation_offset must not be negative")
        if self.sample_rate is not None and (
            isinstance(self.sample_rate, bool)
            or not isinstance(self.sample_rate, int)
            or self.sample_rate <= 0
        ):
            raise ValueError(
                "sample_rate must be a non-bool positive integer or None"
            )
        if self.fade is not None and not isinstance(self.fade, AudioFadeEnvelope):
            raise TypeError("fade must be a AudioFadeEnvelope or None")
        if self.effects is not None and not isinstance(
            self.effects, AudioElementEffects
        ):
            raise TypeError("effects must be AudioElementEffects or None")


@dataclass(frozen=True, slots=True)
class ProgramExecutionWindowAudioSegment:
    """One contiguous Program-time range with its ordered audio contributions."""

    timeline_range: TimeRange
    contributions: tuple[ProgramExecutionWindowAudio, ...]

    def __post_init__(self) -> None:
        timeline_range = _require_time_range(
            self.timeline_range,
            field_name="timeline_range",
        )
        if not isinstance(self.contributions, tuple):
            raise TypeError("contributions must be a tuple")
        if any(
            not isinstance(value, ProgramExecutionWindowAudio)
            for value in self.contributions
        ):
            raise TypeError(
                "contributions must contain ProgramExecutionWindowAudio values"
            )
        for contribution in self.contributions:
            expected = Time.seconds(
                timeline_range.duration.to_fraction() * contribution.speed
            )
            if contribution.source_range.duration != expected:
                raise ValueError(
                    "audio source_range must equal the segment duration "
                    "scaled by speed"
                )


def _rate_fraction(frame_rate: FrameRate) -> Fraction:
    return Fraction(frame_rate.numerator, frame_rate.denominator)


def _resolve_video_sample(
    source_time: Time,
    video: ProgramExecutionWindowVideo,
) -> tuple[Time, int | None]:
    """Map one exact source time to the canonical conformed sample."""

    frame_rate = video.frame_rate
    conforms_by_time_map = video.hold or video.speed != 1
    if video.conform is ConformPolicy.NONE and not conforms_by_time_map:
        if frame_rate is None:
            return source_time, None
        position = source_time.to_fraction() * _rate_fraction(frame_rate)
        if position.denominator != 1:
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "conform=none Program source time must align to frame_rate",
                entity_id=video.clip_id,
            )
        return source_time, position.numerator
    if (
        video.conform is not ConformPolicy.NEAREST_FRAME
        and not conforms_by_time_map
    ) or frame_rate is None:
        raise CoreError(
            ErrorCode.UNSUPPORTED_CONFORM,
            "Preview Program nearest_frame requires a known frame_rate",
            entity_id=video.clip_id,
        )
    position = source_time.to_fraction() * _rate_fraction(frame_rate)
    earlier = position.numerator // position.denominator
    remainder = position.numerator % position.denominator
    source_frame = (
        earlier if remainder * 2 <= position.denominator else earlier + 1
    )
    if video.declared_duration is not None:
        end_position = (
            video.declared_duration.to_fraction() * _rate_fraction(frame_rate)
        )
        last_frame = -(-end_position.numerator // end_position.denominator) - 1
        source_frame = min(source_frame, last_frame)
    return Time.frames(source_frame, frame_rate), source_frame


@dataclass(frozen=True, slots=True)
class ProgramExecutionWindow:
    """An immutable, half-open, bounded Program-time execution window.

    The window also carries the exact `ProgramCanvasIntent` frozen by Program
    semantics.  It is the single place an executor learns the canvas fit,
    alignment, background and crop/stretch policy without reinterpreting
    Track/Clip or guessing from the window, widget or source.  The source pixel
    aspect remains an admission/preflight resource fact carried by the preview
    demand.
    """

    correlation: ProgramInputCorrelation
    range: TimeRange | None
    edit_rate: FrameRate
    duration: Time
    canvas_intent: ProgramCanvasIntent
    video: tuple[ProgramExecutionWindowVideo, ...]
    audio: tuple[ProgramExecutionWindowAudioSegment, ...]
    has_audio_after_range: bool
    captions: tuple[ProgramCaptionLayer, ...] = ()
    graphics: tuple[ProgramGraphicsLayer, ...] = ()
    audio_limiter: AudioLimiter = AudioLimiter()

    def __post_init__(self) -> None:
        if not isinstance(self.correlation, ProgramInputCorrelation):
            raise TypeError("correlation must be a ProgramInputCorrelation")
        if not isinstance(self.edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        if not isinstance(self.audio_limiter, AudioLimiter):
            raise TypeError("audio_limiter must be an AudioLimiter")
        if not isinstance(self.canvas_intent, ProgramCanvasIntent):
            raise TypeError("canvas_intent must be a ProgramCanvasIntent")
        duration = _require_time(self.duration, field_name="duration")
        if duration < Time.zero():
            raise ValueError("duration must not be negative")
        if not isinstance(self.has_audio_after_range, bool):
            raise TypeError("has_audio_after_range must be a bool")
        if not isinstance(self.captions, tuple) or any(
            not isinstance(value, ProgramCaptionLayer)
            for value in self.captions
        ):
            raise TypeError("captions must be a tuple of ProgramCaptionLayer")
        if not isinstance(self.graphics, tuple) or any(
            not isinstance(value, ProgramGraphicsLayer)
            for value in self.graphics
        ):
            raise TypeError(
                "graphics must be a tuple of ProgramGraphicsLayer"
            )
        if not isinstance(self.video, tuple):
            raise TypeError("video must be a tuple")
        if any(
            not isinstance(value, ProgramExecutionWindowVideo)
            for value in self.video
        ):
            raise TypeError(
                "video must contain ProgramExecutionWindowVideo values"
            )
        if not isinstance(self.audio, tuple):
            raise TypeError("audio must be a tuple")
        if any(
            not isinstance(value, ProgramExecutionWindowAudioSegment)
            for value in self.audio
        ):
            raise TypeError(
                "audio must contain ProgramExecutionWindowAudioSegment values"
            )
        if self.range is None:
            if duration != Time.zero():
                raise ValueError("a window without a range must be empty")
            if self.video or self.audio or self.captions or self.graphics:
                raise ValueError("a window without a range has no contributions")
            if self.has_audio_after_range:
                raise ValueError(
                    "a window without a range cannot have audio after it"
                )
            return

        window_range = _require_time_range(self.range, field_name="range")
        if duration <= Time.zero():
            raise ValueError("a non-empty window requires a positive duration")
        if window_range.end > duration:
            raise ValueError("window range must not exceed the Program EOS")
        expected = window_range.start
        for segment in self.audio:
            if segment.timeline_range.start != expected:
                raise ValueError(
                    "audio segments must be ordered and partition the range"
                )
            expected = segment.timeline_range.end
        if expected != window_range.end:
            raise ValueError(
                "audio segments must partition the whole window range"
            )
        previous_start: Time | None = None
        for value in self.video:
            if value.timeline_range.start < window_range.start:
                raise ValueError("video layer must be inside the window")
            if value.timeline_range.end > window_range.end:
                raise ValueError("video layer must be inside the window")
            if (
                previous_start is not None
                and value.timeline_range.start < previous_start
            ):
                raise ValueError(
                    "video layers must be ordered by timeline start"
                )
            previous_start = value.timeline_range.start
        previous_caption_start: Time | None = None
        for caption in self.captions:
            if (
                caption.timeline_range.start < window_range.start
                or caption.timeline_range.end > window_range.end
            ):
                raise ValueError("caption layer must be inside the window")
            if (
                previous_caption_start is not None
                and caption.timeline_range.start < previous_caption_start
            ):
                raise ValueError(
                    "caption layers must be ordered by timeline start"
                )
            previous_caption_start = caption.timeline_range.start
        # Title/Graphics object ranges stay unclipped: the Fade ramp is always
        # measured from the object's own edges, so a window layer only has to
        # overlap the window.
        for graphics in self.graphics:
            if not graphics.timeline_range.overlaps(window_range):
                raise ValueError("graphics layer must overlap the window")

    def graphics_at(self, at: Time) -> tuple[ProgramGraphicsLayer, ...]:
        """Return every Title/Graphics object visible at one Program frame.

        The result keeps the visible Timeline Track order (lower index first), so
        it is exactly the program stacking order the shared graphics stage
        paints. Object ranges are never clipped, which keeps the per-frame Fade
        alpha identical to Export.
        """

        if not isinstance(at, Time):
            raise TypeError("at must be a Time")
        if self.range is None or not self.range.contains(at):
            return ()
        frame_position = at.to_fraction() * Fraction(
            self.edit_rate.numerator,
            self.edit_rate.denominator,
        )
        frame_index = frame_position.numerator // frame_position.denominator
        frame_time = Time.frames(frame_index, self.edit_rate)
        layers: list[ProgramGraphicsLayer] = []
        for layer in self.graphics:
            if not layer.timeline_range.contains(at):
                continue
            layers.append(
                ProgramGraphicsLayer(
                    track_id=layer.track_id,
                    track_index=layer.track_index,
                    object_id=layer.object_id,
                    kind=layer.kind,
                    timeline_range=layer.timeline_range,
                    graphics=layer.graphics,
                    frame_time=frame_time,
                )
            )
        return tuple(layers)

    def caption_at(self, at: Time) -> ProgramCaptionLayer | None:
        """Return the main-Track cue visible at one Program frame, if any."""

        if not isinstance(at, Time):
            raise TypeError("at must be a Time")
        if self.range is None or not self.range.contains(at):
            return None
        for caption in self.captions:
            if caption.timeline_range.contains(at):
                frame_position = at.to_fraction() * Fraction(
                    self.edit_rate.numerator,
                    self.edit_rate.denominator,
                )
                frame_index = (
                    frame_position.numerator // frame_position.denominator
                )
                return ProgramCaptionLayer(
                    track_id=caption.track_id,
                    cue_id=caption.cue_id,
                    language=caption.language,
                    text=caption.text,
                    style=caption.style,
                    timeline_range=caption.timeline_range,
                    frame_time=Time.frames(frame_index, self.edit_rate),
                )
        return None

    def video_samples_at(
        self,
        at: Time,
    ) -> tuple[ProgramExecutionWindowVideoSample, ...]:
        """Resolve every ordered layer sample demand at one Program time.

        The result is bottom-to-top: the last item is the top layer. An empty
        tuple means no layer covers ``at`` (Program gap / uncovered canvas).
        """

        if self.range is None or not self.range.contains(at):
            return ()
        samples: list[ProgramExecutionWindowVideoSample] = []
        for video in self.video:
            if not video.timeline_range.contains(at):
                continue
            source_time = video.source_time_at(at)
            sample_time, source_frame = _resolve_video_sample(source_time, video)
            samples.append(
                ProgramExecutionWindowVideoSample(
                    video=video,
                    program_time=at,
                    source_time=source_time,
                    sample_time=sample_time,
                    source_frame=source_frame,
                )
            )
        return tuple(samples)

    def audio_segment_at(
        self,
        at: Time,
    ) -> ProgramExecutionWindowAudioSegment | None:
        """Return the audio segment covering one Program time, if any."""

        if self.range is None or not self.range.contains(at):
            return None
        for segment in self.audio:
            if segment.timeline_range.contains(at):
                return segment
        return None

    def has_future_audio(self, at: Time) -> bool:
        """True when any canonical audio contribution remains at or after ``at``."""

        for segment in self.audio:
            if segment.timeline_range.end > at and segment.contributions:
                return True
        return self.has_audio_after_range


def _dependency(
    dependencies: Mapping[ProgramSourceKey, ProgramSourceDependency],
    source: ProgramSourceKey,
) -> ProgramSourceDependency:
    try:
        return dependencies[source]
    except KeyError as error:
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Program source dependency is missing",
            entity_id=source.asset_id,
        ) from error


def _video_contribution(
    source: ProgramSourceKey,
    *,
    track_id: EntityId,
    clip_id: EntityId,
    element_id: EntityId,
    timeline_range: TimeRange,
    source_range: TimeRange,
    conform: ConformPolicy,
    transform: ClipTransform,
    opacity: Fraction,
    blend_mode: ClipBlendMode,
    effects: tuple[ClipEffect, ...],
    color: ClipColorAdjustments,
    lut: ClipCreativeLut | None,
    transition_group: int | None,
    mix_weight: Fraction,
    fade_color: TransitionColor | None,
    speed: Fraction,
    hold: bool,
    dependencies: Mapping[ProgramSourceKey, ProgramSourceDependency],
    revisions: Mapping[str, int],
) -> ProgramExecutionWindowVideo:
    dependency = _dependency(dependencies, source)
    display_transform = dependency.display_transform
    if display_transform is None:
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Program video dependency has no display transform",
            entity_id=source.asset_id,
        )
    return ProgramExecutionWindowVideo(
        track_id=track_id,
        clip_id=clip_id,
        element_id=element_id,
        source=source,
        timeline_range=timeline_range,
        source_range=source_range,
        conform=conform,
        frame_rate=dependency.frame_rate,
        declared_duration=dependency.declared_duration,
        display_transform=display_transform,
        transform=transform,
        opacity=opacity,
        blend_mode=blend_mode,
        effects=effects,
        color=color,
        lut=lut,
        media_target=dependency.semantic_media_target,
        binding=dependency.binding,
        media_revision=revisions.get(source.asset_id),
        transition_group=transition_group,
        mix_weight=mix_weight,
        fade_color=fade_color,
        speed=speed,
        hold=hold,
    )


def _audio_contribution(
    source: ProgramSourceKey,
    *,
    level_db: Fraction,
    channels: tuple[int, int] | None,
    fade: AudioFadeEnvelope | None,
    track_id: EntityId,
    clip_id: EntityId,
    element_id: EntityId,
    source_range: TimeRange,
    speed: Fraction,
    effects: AudioElementEffects | None,
    dependencies: Mapping[ProgramSourceKey, ProgramSourceDependency],
    revisions: Mapping[str, int],
) -> ProgramExecutionWindowAudio:
    dependency = _dependency(dependencies, source)
    return ProgramExecutionWindowAudio(
        level_db=level_db,
        channels=channels,
        fade=fade,
        effects=effects,
        track_id=track_id,
        clip_id=clip_id,
        element_id=element_id,
        source=source,
        source_range=source_range,
        speed=speed,
        media_target=dependency.semantic_media_target,
        binding=dependency.binding,
        media_revision=revisions.get(source.asset_id),
        presentation_offset=dependency.presentation_offset,
        sample_rate=dependency.declared_sample_rate,
    )


def compile_program_execution_window(
    program: ProgramEvaluationSuccess,
    *,
    window_range: TimeRange | None = None,
    source_revisions: Mapping[str, int] | None = None,
) -> ProgramExecutionWindow:
    """Compile one bounded execution window from a FULL Program value.

    ``window_range`` selects a half-open Program-time range inside ``[0, EOS)``.
    ``None`` selects the whole Program for non-empty Programs; an empty Program
    always compiles to a window without a range.  ``source_revisions`` is a
    pure asset-id to media observation revision mapping supplied by the caller;
    a source without a revision is recorded as ``None`` and the consumer must
    reject the corresponding demand instead of guessing.
    """

    if type(program) is not ProgramEvaluationSuccess:
        raise TypeError("program must be an exact ProgramEvaluationSuccess")
    semantics = program.semantics
    if not isinstance(semantics, ProgramFullSemantics):
        raise ValueError("execution window requires FULL Program semantics")
    revisions = _canonical_source_revisions(source_revisions)
    dependencies = {
        dependency.source: dependency
        for dependency in program.source_dependencies
    }
    header = semantics.header
    if header.eos == Time.zero():
        if window_range is not None:
            raise ValueError("an empty Program has no execution range")
        return ProgramExecutionWindow(
            correlation=program.correlation,
            range=None,
            edit_rate=header.edit_rate,
            duration=header.eos,
            canvas_intent=header.canvas_intent,
            video=(),
            audio=(),
            has_audio_after_range=False,
            audio_limiter=header.audio_limiter,
            captions=(),
        )

    if window_range is None:
        window_range = TimeRange(Time.zero(), header.eos)
    window_range = _require_time_range(window_range, field_name="window_range")
    if window_range.end > header.eos:
        raise ValueError("window range must not cross the Program EOS")

    video: list[ProgramExecutionWindowVideo] = []
    audio: list[ProgramExecutionWindowAudioSegment] = []
    transition_groups: dict[str, int] = {}
    for segment in semantics.segments:
        if not segment.timeline_range.overlaps(window_range):
            continue
        start = max(segment.timeline_range.start, window_range.start)
        end = min(segment.timeline_range.end, window_range.end)
        clipped = TimeRange(start, end - start)
        offset = start - segment.timeline_range.start
        for span in segment.video_layers:
            transition_group = None
            if span.transition_id is not None:
                transition_group = transition_groups.setdefault(
                    span.transition_id, len(transition_groups)
                )
            video.append(
                _video_contribution(
                    span.source,
                    track_id=span.track_id,
                    clip_id=span.clip_id,
                    element_id=span.element_id,
                    timeline_range=clipped,
                    source_range=(
                        span.source_range
                        if span.hold
                        else TimeRange(
                            span.source_range.start
                            + Time.seconds(
                                offset.to_fraction() * span.speed
                            ),
                            Time.seconds(
                                clipped.duration.to_fraction() * span.speed
                            ),
                        )
                    ),
                    conform=span.conform,
                    speed=span.speed,
                    hold=span.hold,
                    transform=span.transform,
                    opacity=span.opacity,
                    blend_mode=span.blend_mode,
                    effects=span.effects,
                    color=span.color,
                    lut=span.lut,
                    transition_group=transition_group,
                    mix_weight=span.mix_weight,
                    fade_color=span.fade_color,
                    dependencies=dependencies,
                    revisions=revisions,
                )
            )
        contributions = tuple(
            _audio_contribution(
                contribution.source,
                level_db=contribution.level_db,
                channels=contribution.channels,
                fade=contribution.fade,
                effects=contribution.effects,
                track_id=contribution.track_id,
                clip_id=contribution.clip_id,
                element_id=contribution.element_id,
                source_range=TimeRange(
                    contribution.source_range.start
                    + Time.seconds(offset.to_fraction() * contribution.speed),
                    Time.seconds(
                        clipped.duration.to_fraction() * contribution.speed
                    ),
                ),
                speed=contribution.speed,
                dependencies=dependencies,
                revisions=revisions,
            )
            for contribution in segment.audio_contributions
        )
        audio.append(
            ProgramExecutionWindowAudioSegment(
                timeline_range=clipped,
                contributions=contributions,
            )
        )

    has_audio_after_range = any(
        segment.audio_contributions
        and segment.timeline_range.end > window_range.end
        for segment in semantics.segments
    )
    captions: list[ProgramCaptionLayer] = []
    for caption in semantics.caption_layers:
        if not caption.timeline_range.overlaps(window_range):
            continue
        captions.append(
            ProgramCaptionLayer(
                track_id=caption.track_id,
                cue_id=caption.cue_id,
                language=caption.language,
                text=caption.text,
                style=caption.style,
                timeline_range=TimeRange(
                    max(caption.timeline_range.start, window_range.start),
                    min(caption.timeline_range.end, window_range.end)
                    - max(caption.timeline_range.start, window_range.start),
                ),
            )
        )
    graphics: list[ProgramGraphicsLayer] = [
        layer
        for layer in semantics.graphics_layers
        if layer.timeline_range.overlaps(window_range)
    ]
    return ProgramExecutionWindow(
        correlation=program.correlation,
        range=window_range,
        edit_rate=header.edit_rate,
        duration=header.eos,
        canvas_intent=header.canvas_intent,
        video=tuple(video),
        audio=tuple(audio),
        has_audio_after_range=has_audio_after_range,
        audio_limiter=header.audio_limiter,
        captions=tuple(captions),
        graphics=tuple(graphics),
    )


__all__ = [
    "ProgramExecutionWindow",
    "ProgramExecutionWindowAudio",
    "ProgramExecutionWindowAudioSegment",
    "ProgramExecutionWindowVideo",
    "ProgramExecutionWindowVideoSample",
    "compile_program_execution_window",
]
