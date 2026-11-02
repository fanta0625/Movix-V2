from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Final, TypeAlias

from movix.core import (
    Asset,
    AudioStream,
    ClipBlendMode,
    ConformPolicy,
    EntityId,
    ContainerStreamBinding,
    CoreError,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    TransitionColor,
    TransitionKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
    validate_timeline_transitions,
)
from movix.core._caption import CaptionCue
from movix.core._animation_sticker import AnimationStickerObject
from movix.core._graphics import GraphicsItem
from movix.core._clip import (
    AudioElement,
    Clip,
    VideoElement,
    absolute_element_range,
)
from movix.core._project import Project, Sequence
from movix.core._project_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from movix.core._timeline import Timeline, Track

from ._element_evaluation import (
    ElementContributionKey,
    ProgramTransitionContext,
    VisibleVideoLayer,
    _program_audio_fade,
    collect_boundaries,
    select_audio_contributions,
    select_video_layers,
    transition_contexts,
    transition_layer_weights,
    video_contribution,
)

from .models import (
    PROGRAM_SEMANTICS_VERSION,
    FullProgramQuery,
    ProgramAlignment,
    ProgramAudioSpan,
    ProgramBackground,
    ProgramCapabilityKind,
    ProgramCapabilityRequirement,
    ProgramCanvasIntent,
    ProgramContentKind,
    ProgramEvaluationInvalid,
    ProgramEvaluationIssue,
    ProgramEvaluationMode,
    ProgramEvaluationQuery,
    ProgramEvaluationResult,
    ProgramEvaluationSuccess,
    ProgramEvaluationUnknown,
    ProgramCaptionLayer,
    ProgramGraphicsLayer,
    ProgramFullSemantics as _ProgramFullSemantics,
    ProgramHeader,
    ProgramInputCorrelation,
    ProgramInstantAudio,
    ProgramInstantSemantics,
    ProgramInstantVideo,
    ProgramInvalidCode,
    ProgramMediaRevisionConstraint,
    ProgramRangeRequest,
    ProgramRangeSemantics as _ProgramRangeSemantics,
    ProgramSegment as _ProgramSegment,
    ProgramSourceDependency,
    ProgramSourceKey,
    ProgramTimeQuery,
    ProgramTimeState,
    ProgramUnknownCode,
    ProgramVideoLayer,
    _AUDIO_REQUIRED_FACTS,
    _VIDEO_REQUIRED_FACTS,
    _frame_time_at,
)


__all__ = (
    "evaluate_full_program",
    "evaluate_program_at",
    "evaluate_program_range",
)


@dataclass(frozen=True, slots=True)
class _ProgramEvaluationAdmission:
    project: Project
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    project_snapshot: ProjectSemanticSnapshot
    content_end: Time
    requested_range: TimeRange | None


@dataclass(frozen=True, slots=True)
class _ProgramEvaluationScope:
    mode: ProgramEvaluationMode
    time_range: TimeRange | None
    at: Time | None

    def __post_init__(self) -> None:
        if not isinstance(self.mode, ProgramEvaluationMode):
            raise TypeError("mode must be a ProgramEvaluationMode")
        if self.mode is ProgramEvaluationMode.TIME:
            if not isinstance(self.at, Time) or self.time_range is not None:
                raise ValueError("TIME scope requires only an exact at value")
            return
        if self.at is not None:
            raise ValueError("FULL and RANGE scopes must not contain at")
        if self.mode is ProgramEvaluationMode.RANGE:
            if not isinstance(self.time_range, TimeRange):
                raise ValueError("RANGE scope requires an exact TimeRange")
            return
        if self.time_range is not None and not isinstance(
            self.time_range,
            TimeRange,
        ):
            raise TypeError("FULL scope time_range must be a TimeRange or None")


@dataclass(frozen=True, slots=True)
class _ProgramVideoIntervalSelection:
    timeline_range: TimeRange
    layers: tuple[ProgramVideoLayer, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.timeline_range, TimeRange):
            raise TypeError("timeline_range must be a TimeRange")
        if not isinstance(self.layers, tuple) or any(
            not isinstance(layer, ProgramVideoLayer) for layer in self.layers
        ):
            raise TypeError("layers must contain ProgramVideoLayer values")
        for layer in self.layers:
            if layer.timeline_range != self.timeline_range:
                raise ValueError(
                    "layer timeline_range must equal interval timeline_range"
                )


_ProgramEvaluationAdmissionResult: TypeAlias = (
    _ProgramEvaluationAdmission
    | ProgramEvaluationInvalid
    | ProgramEvaluationUnknown
)


_CORE_RELATED_ENTITY_DETAIL_KEYS: Final = (
    "asset_id",
    "audio_asset_id",
    "audio_clip_id",
    "audio_stream_id",
    "clip_id",
    "conflicting_item_id",
    "conflicting_link_id",
    "conflicting_sequence_id",
    "first_sequence_id",
    "left_audio_clip_id",
    "left_link_id",
    "left_video_clip_id",
    "link_id",
    "project_id",
    "right_audio_clip_id",
    "right_clip_id",
    "right_link_id",
    "right_video_clip_id",
    "sequence_id",
    "source_timeline_id",
    "stream_id",
    "timeline_id",
    "track_id",
    "video_asset_id",
    "video_clip_id",
    "video_stream_id",
)


# Program Semantic Evaluation v0.1 treats Core enums as closed inputs.  Keep
# these member lists explicit: iterating an Enum class here would silently
# teach an older evaluator about a member added by a future Core release.
_V0_1_STREAM_KINDS: Final = (
    StreamKind.VIDEO,
    StreamKind.AUDIO,
)
_V0_1_VIDEO_FRAME_RATE_MODES: Final = (
    VideoFrameRateMode.CONSTANT,
    VideoFrameRateMode.VARIABLE,
    VideoFrameRateMode.UNKNOWN,
)
_V0_1_TRACK_KINDS: Final = (
    TrackKind.MEDIA,
    TrackKind.CAPTION,
    TrackKind.GRAPHICS,
)
_V0_1_CONFORM_POLICIES: Final = (
    ConformPolicy.NONE,
    ConformPolicy.NEAREST_FRAME,
)


def _admit_program_evaluation(
    project: object,
    *,
    correlation: ProgramInputCorrelation,
    query: ProgramEvaluationQuery,
) -> _ProgramEvaluationAdmissionResult:
    if not isinstance(project, Project):
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=(
                ProgramEvaluationIssue(
                    code=ProgramInvalidCode.INVALID_PROJECT_TYPE,
                    path="project",
                ),
            ),
        )

    try:
        project.validate()
        validate_timeline_transitions(
            project.timeline,
            edit_rate=project.sequence.program_settings.edit_rate,
            assets={asset.id: asset for asset in project.assets},
        )
    except CoreError as error:
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=(_core_graph_issue(error),),
        )

    project_snapshot = create_project_semantic_snapshot(project)
    correlation_issues = _validate_correlation(
        project,
        correlation=correlation,
        project_snapshot=project_snapshot,
    )
    if correlation_issues:
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=correlation_issues,
        )

    query_issues, requested_range = _validate_query(
        query,
        content_end=project.timeline.duration,
    )
    if query_issues:
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=query_issues,
        )

    unknown_issues = _scan_program_unknowns(project)
    if unknown_issues:
        return ProgramEvaluationUnknown(
            correlation=correlation,
            query=query,
            issues=unknown_issues,
        )

    return _ProgramEvaluationAdmission(
        project=project,
        correlation=correlation,
        query=query,
        project_snapshot=project_snapshot,
        content_end=project.timeline.duration,
        requested_range=requested_range,
    )


def _build_program_header(
    admission: _ProgramEvaluationAdmission,
) -> ProgramHeader:
    settings = admission.project.sequence.program_settings
    return ProgramHeader(
        semantics_version=PROGRAM_SEMANTICS_VERSION,
        program_start=Time.zero(),
        content_end=admission.content_end,
        eos=admission.content_end,
        edit_rate=settings.edit_rate,
        canvas_intent=ProgramCanvasIntent(
            canvas=settings.canvas,
            alignment=ProgramAlignment.CENTER,
            background=ProgramBackground.BLACK,
        ),
        audio_limiter=settings.audio_limiter,
    )


def _build_program_evaluation_scope(
    admission: _ProgramEvaluationAdmission,
) -> _ProgramEvaluationScope:
    query = admission.query
    if isinstance(query, ProgramTimeQuery):
        return _ProgramEvaluationScope(
            mode=ProgramEvaluationMode.TIME,
            time_range=None,
            at=query.at,
        )
    if isinstance(query, ProgramRangeRequest):
        if admission.requested_range is None:
            raise RuntimeError("admitted RANGE query must contain requested_range")
        return _ProgramEvaluationScope(
            mode=ProgramEvaluationMode.RANGE,
            time_range=admission.requested_range,
            at=None,
        )

    return _ProgramEvaluationScope(
        mode=ProgramEvaluationMode.FULL,
        time_range=(
            None
            if admission.content_end == Time.zero()
            else TimeRange(Time.zero(), admission.content_end)
        ),
        at=None,
    )


def _collect_program_candidate_boundaries(
    admission: _ProgramEvaluationAdmission,
    *,
    scope: _ProgramEvaluationScope,
) -> tuple[Time, ...]:
    if scope.time_range is None:
        return ()
    return collect_boundaries(admission.project, scope=scope.time_range)


def _resolve_video_sample(
    stream: VideoStream,
    *,
    source_time: Time,
    conform: ConformPolicy,
) -> tuple[Time, int | None]:
    """Resolve stream-local source time to the sample time and frame number."""

    if conform is ConformPolicy.NONE:
        frame_rate = stream.frame_rate
        if frame_rate is not None and frame_rate.is_aligned(source_time):
            position = (
                source_time.to_fraction()
                * frame_rate.numerator
                / frame_rate.denominator
            )
            return source_time, int(position)
        return source_time, None
    if conform is ConformPolicy.NEAREST_FRAME:
        if stream.frame_rate is None:
            raise CoreError(
                ErrorCode.UNSUPPORTED_CONFORM,
                "nearest_frame requires a known source frame_rate",
                entity_id=stream.id,
            )
        rate = stream.frame_rate
        position = (
            source_time.to_fraction() * rate.numerator / rate.denominator
        )
        rounded = int(position + Fraction(1, 2))
        candidates = sorted({rounded, rounded - 1})
        valid = [
            candidate
            for candidate in candidates
            if candidate >= 0
            and (
                stream.duration is None
                or Time.frames(candidate, rate) < stream.duration
            )
        ]
        best = min(
            valid,
            key=lambda candidate: abs(
                Time.frames(candidate, rate).to_fraction()
                - source_time.to_fraction()
            ),
        )
        return Time.frames(best, rate), best
    raise CoreError(
        ErrorCode.UNSUPPORTED_CONFORM,
        "Resolver does not support this conform policy",
        entity_id=stream.id,
        details={"conform": repr(conform)},
    )


def _program_video_layer(
    layer: VisibleVideoLayer,
    *,
    timeline_range: TimeRange,
) -> ProgramVideoLayer:
    contribution = video_contribution(layer, timeline_range=timeline_range)
    return ProgramVideoLayer(
        track_id=layer.key.track_id,
        clip_id=layer.key.clip_id,
        element_id=layer.key.element_id,
        source=ProgramSourceKey(
            asset_id=layer.key.asset_id,
            stream_id=layer.key.stream_id,
            kind=StreamKind.VIDEO,
        ),
        timeline_range=timeline_range,
        source_range=contribution.source_range,
        conform=layer.conform,
        transform=layer.transform,
        speed=contribution.speed,
        hold=contribution.hold,
        opacity=layer.opacity,
        blend_mode=layer.blend_mode,
        effects=layer.effects,
        color=layer.color,
        lut=layer.lut,
    )


def _transition_video_layer(
    project: Project,
    *,
    track_index: int,
    clip: Clip,
    video: VideoElement,
    at: Time,
    timeline_range: TimeRange,
    transition_id: EntityId,
    mix_weight: Fraction,
    fade_color: TransitionColor | None,
) -> ProgramVideoLayer:
    """Build one transition-annotated layer with virtual handle mapping."""

    compositing = clip.compositing
    if compositing is None:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Transition Clip has no compositing",
            entity_id=clip.id,
        )
    absolute = absolute_element_range(clip, video)
    if clip.is_freeze:
        # A freeze layer always shows its single held source frame, whatever
        # virtual handle the transition asks for.
        source_range = TimeRange(
            video.source_range.start,
            video.source_range.duration,
        )
    else:
        source_range = TimeRange(
            video.source_range.start
            + clip.source_offset_at(timeline_range.start - absolute.start),
            Time.seconds(timeline_range.duration.to_fraction() * clip.speed),
        )
    return ProgramVideoLayer(
        track_id=project.timeline.tracks[track_index].id,
        clip_id=clip.id,
        element_id=video.id,
        source=ProgramSourceKey(
            asset_id=video.asset_id,
            stream_id=video.stream_id,
            kind=StreamKind.VIDEO,
        ),
        timeline_range=timeline_range,
        source_range=source_range,
        conform=video.conform,
        transform=compositing.transform,
        opacity=compositing.opacity,
        blend_mode=compositing.blend_mode,
        color=(
            clip.color
            if clip.color is not None
            else ClipColorAdjustments()
        ),
        lut=clip.lut,
        effects=tuple(
            effect for effect in clip.effects
            if effect.active_at(timeline_range.start - clip.timeline_range.start)
        ),
        transition_id=transition_id,
        mix_weight=mix_weight,
        fade_color=fade_color,
        speed=clip.speed,
        hold=clip.is_freeze,
    )


def _video_layers_at(
    project: Project,
    *,
    at: Time,
    timeline_range: TimeRange,
) -> tuple[ProgramVideoLayer, ...]:
    """Resolve every visible layer at one edit-frame instant.

    A Cross Dissolve replaces the participating same-Track Clip with both exact
    weighted layers; a one-sided Fade annotates its Clip layer with the Fade
    color and exact clip weight. All other layers keep their normal Program
    ordering. The result is bottom-to-top.
    """

    rate = project.sequence.program_settings.edit_rate
    normal = select_video_layers(project, at=at)
    contexts = tuple(
        context
        for context in transition_contexts(project)
        if context.timeline_range.contains(at)
    )
    if not contexts:
        return tuple(
            _program_video_layer(layer, timeline_range=timeline_range)
            for layer in normal
        )
    participating: set[tuple[int, EntityId]] = set()
    for context in contexts:
        participating.add(
            (context.track_index, context.transition.left_clip_id)
        )
        if context.transition.right_clip_id is not None:
            participating.add(
                (context.track_index, context.transition.right_clip_id)
            )
    normal_by_track: dict[int, list[VisibleVideoLayer]] = {}
    for layer in normal:
        track_index = layer.order[0]
        if (track_index, layer.key.clip_id) in participating:
            continue
        normal_by_track.setdefault(track_index, []).append(layer)
    transition_by_track: dict[
        int, list[tuple[tuple[Fraction, int], ProgramVideoLayer]]
    ] = {}
    for context in contexts:
        weights = transition_layer_weights(
            context, at=at, edit_rate=rate
        )
        if context.is_two_clip:
            left_weight, right_weight = weights
            assert right_weight is not None
            transition_by_track.setdefault(
                context.track_index, []
            ).append(
                (
                    (context.timeline_range.start.to_fraction(), 0),
                    _transition_video_layer(
                        project,
                        track_index=context.track_index,
                        clip=context.left_clip,
                        video=context.left_video,
                        at=at,
                        timeline_range=timeline_range,
                        transition_id=context.transition.id,
                        mix_weight=left_weight,
                        fade_color=None,
                    ),
                )
            )
            assert context.right_clip is not None
            assert context.right_video is not None
            transition_by_track[
                context.track_index
            ].append(
                (
                    (context.timeline_range.start.to_fraction(), 1),
                    _transition_video_layer(
                        project,
                        track_index=context.track_index,
                        clip=context.right_clip,
                        video=context.right_video,
                        at=at,
                        timeline_range=timeline_range,
                        transition_id=context.transition.id,
                        mix_weight=right_weight,
                        fade_color=None,
                    ),
                )
            )
            continue
        clip_weight = weights[0]
        color = context.transition.color
        assert color is not None
        transition_by_track.setdefault(context.track_index, []).append(
            (
                (context.timeline_range.start.to_fraction(), 0),
                _transition_video_layer(
                    project,
                    track_index=context.track_index,
                    clip=context.left_clip,
                    video=context.left_video,
                    at=at,
                    timeline_range=timeline_range,
                    transition_id=context.transition.id,
                    mix_weight=clip_weight,
                    fade_color=color,
                ),
            )
        )
    result: list[ProgramVideoLayer] = []
    for track_index in range(len(project.timeline.tracks)):
        for _order, layer in sorted(
            transition_by_track.get(track_index, []),
            key=lambda item: item[0],
        ):
            result.append(layer)
        result.extend(
            _program_video_layer(layer, timeline_range=timeline_range)
            for layer in normal_by_track.get(track_index, [])
        )
    return tuple(result)


def _select_video_intervals(
    admission: _ProgramEvaluationAdmission,
    *,
    scope: _ProgramEvaluationScope,
) -> tuple[_ProgramVideoIntervalSelection, ...]:
    boundaries = _collect_program_candidate_boundaries(
        admission,
        scope=scope,
    )
    edit_rate = admission.project.sequence.program_settings.edit_rate
    intervals: list[_ProgramVideoIntervalSelection] = []
    for start, end in zip(boundaries, boundaries[1:]):
        timeline_range = TimeRange.from_start_end(start, end)
        frame_time = _frame_time_at(start, edit_rate)
        layers = _video_layers_at(
            admission.project,
            at=frame_time,
            timeline_range=timeline_range,
        )
        intervals.append(
            _ProgramVideoIntervalSelection(
                timeline_range=timeline_range,
                layers=layers,
            )
        )
    return tuple(intervals)


def _select_audio_contributions_for_interval(
    admission: _ProgramEvaluationAdmission,
    *,
    timeline_range: TimeRange,
) -> tuple[ProgramAudioSpan, ...]:
    if (
        timeline_range.start < Time.zero()
        or timeline_range.end > admission.content_end
    ):
        raise RuntimeError("Program audio interval must stay within Program EOS")

    contributions: list[ProgramAudioSpan] = []
    for contribution in select_audio_contributions(
        admission.project,
        timeline_range=timeline_range,
    ):
        contributions.append(
            ProgramAudioSpan(
                track_id=contribution.key.track_id,
                clip_id=contribution.key.clip_id,
                element_id=contribution.key.element_id,
                source=ProgramSourceKey(
                    asset_id=contribution.key.asset_id,
                    stream_id=contribution.key.stream_id,
                    kind=StreamKind.AUDIO,
                ),
                timeline_range=timeline_range,
                source_range=contribution.source_range,
                level_db=contribution.level_db,
                channels=contribution.channels,
                fade=contribution.fade,
                speed=contribution.speed,
                effects=contribution.effects,
            )
        )
    return tuple(contributions)


def _clip_audio_fade(clip: object) -> "AudioFadeEnvelope | None":
    """Resolve one Clip's persistent audio fade to its program anchors."""

    return _program_audio_fade(clip)


def _select_instant_audio(
    admission: _ProgramEvaluationAdmission,
    *,
    at: Time,
) -> tuple[ProgramInstantAudio, ...]:
    if at < Time.zero():
        raise RuntimeError("admitted Program instant must not be negative")
    if at >= admission.content_end:
        return ()

    contributions: list[ProgramInstantAudio] = []
    solo_active = any(
        track.kind is TrackKind.MEDIA and track.soloed
        for track in admission.project.timeline.tracks
    )
    for track in admission.project.timeline.tracks:
        if track.kind is not TrackKind.MEDIA:
            continue
        if track.muted or (solo_active and not track.soloed):
            continue
        for item in track.items:
            for element in item.elements:
                if not isinstance(element, AudioElement):
                    continue
                if element.muted:
                    continue
                absolute = absolute_element_range(item, element)
                if not absolute.contains(at):
                    continue
                contributions.append(
                    ProgramInstantAudio(
                        track_id=track.id,
                        clip_id=item.id,
                        element_id=element.id,
                        source=ProgramSourceKey(
                            asset_id=element.asset_id,
                            stream_id=element.stream_id,
                            kind=StreamKind.AUDIO,
                        ),
                        level_db=element.mix.level_db + track.audio_level_db,
                        channels=element.mix.channels,
                        fade=_clip_audio_fade(item),
                        effects=element.mix.active_effects,
                        program_time=at,
                        source_time=(
                            element.source_range.start
                            + item.source_offset_at(at - absolute.start)
                        ),
                    )
                )
    return tuple(contributions)


def _build_program_segment(
    *,
    video_interval: _ProgramVideoIntervalSelection,
    audio_contributions: tuple[ProgramAudioSpan, ...],
) -> _ProgramSegment:
    timeline_range = video_interval.timeline_range
    if any(
        contribution.timeline_range != timeline_range
        for contribution in audio_contributions
    ):
        raise RuntimeError(
            "Program audio contribution must match its interval Timeline range"
        )

    video_layers = video_interval.layers

    content_kind = (
        ProgramContentKind.VIDEO_AUDIO
        if video_layers and audio_contributions
        else ProgramContentKind.VIDEO_ONLY
        if video_layers
        else ProgramContentKind.AUDIO_ONLY
        if audio_contributions
        else ProgramContentKind.GAP
    )

    return _ProgramSegment(
        timeline_range=timeline_range,
        content_kind=content_kind,
        video_layers=video_layers,
        audio_contributions=audio_contributions,
    )


def _program_segments_can_merge(
    left: _ProgramSegment,
    right: _ProgramSegment,
) -> bool:
    return (
        left.timeline_range.end == right.timeline_range.start
        and left.content_kind is right.content_kind
        and _program_video_layers_can_merge(
            left.video_layers,
            right.video_layers,
        )
        and _program_audio_contributions_can_merge(
            left.audio_contributions,
            right.audio_contributions,
        )
    )


def _program_video_layers_can_merge(
    left: tuple[ProgramVideoLayer, ...],
    right: tuple[ProgramVideoLayer, ...],
) -> bool:
    return len(left) == len(right) and all(
        left_item.track_id == right_item.track_id
        and left_item.clip_id == right_item.clip_id
        and left_item.element_id == right_item.element_id
        and left_item.source == right_item.source
        and left_item.conform is right_item.conform
        and left_item.transform == right_item.transform
        and left_item.opacity == right_item.opacity
        and left_item.blend_mode == right_item.blend_mode
        and left_item.effects == right_item.effects
        and left_item.transition_id == right_item.transition_id
        and left_item.mix_weight == right_item.mix_weight
        and left_item.fade_color == right_item.fade_color
        and left_item.speed == right_item.speed
        and left_item.hold == right_item.hold
        and left_item.source_range.end == right_item.source_range.start
        for left_item, right_item in zip(left, right)
    )


def _program_audio_contributions_can_merge(
    left: tuple[ProgramAudioSpan, ...],
    right: tuple[ProgramAudioSpan, ...],
) -> bool:
    return len(left) == len(right) and all(
        left_item.track_id == right_item.track_id
        and left_item.clip_id == right_item.clip_id
        and left_item.element_id == right_item.element_id
        and left_item.level_db == right_item.level_db
        and left_item.channels == right_item.channels
        and left_item.effects == right_item.effects
        and left_item.source == right_item.source
        and left_item.speed == right_item.speed
        and left_item.source_range.end == right_item.source_range.start
        for left_item, right_item in zip(left, right)
    )


def _merge_program_segments(
    left: _ProgramSegment,
    right: _ProgramSegment,
) -> _ProgramSegment:
    if not _program_segments_can_merge(left, right):
        raise ValueError("Program segments do not share one continuous mapping")

    timeline_range = TimeRange.from_start_end(
        left.timeline_range.start,
        right.timeline_range.end,
    )
    video_layers = tuple(
        ProgramVideoLayer(
            track_id=left_item.track_id,
            clip_id=left_item.clip_id,
            element_id=left_item.element_id,
            source=left_item.source,
            timeline_range=timeline_range,
            source_range=TimeRange.from_start_end(
                left_item.source_range.start,
                right_item.source_range.end,
            ),
            conform=left_item.conform,
            transform=left_item.transform,
            opacity=left_item.opacity,
            blend_mode=left_item.blend_mode,
            effects=left_item.effects,
            transition_id=left_item.transition_id,
            mix_weight=left_item.mix_weight,
            fade_color=left_item.fade_color,
            speed=left_item.speed,
            hold=left_item.hold,
        )
        for left_item, right_item in zip(
            left.video_layers,
            right.video_layers,
        )
    )

    audio_contributions = tuple(
        ProgramAudioSpan(
            level_db=left_item.level_db,
            channels=left_item.channels,
            track_id=left_item.track_id,
            clip_id=left_item.clip_id,
            element_id=left_item.element_id,
            source=left_item.source,
            timeline_range=timeline_range,
            source_range=TimeRange.from_start_end(
                left_item.source_range.start,
                right_item.source_range.end,
            ),
            speed=left_item.speed,
        )
        for left_item, right_item in zip(
            left.audio_contributions,
            right.audio_contributions,
        )
    )

    return _ProgramSegment(
        timeline_range=timeline_range,
        content_kind=left.content_kind,
        video_layers=video_layers,
        audio_contributions=audio_contributions,
    )


def _build_program_segments(
    *,
    video_intervals: tuple[_ProgramVideoIntervalSelection, ...],
    audio_contributions: tuple[tuple[ProgramAudioSpan, ...], ...],
) -> tuple[_ProgramSegment, ...]:
    if len(video_intervals) != len(audio_contributions):
        raise RuntimeError(
            "Program video intervals and audio contributions must correspond"
        )

    segments: list[_ProgramSegment] = []
    for video_interval, contributions in zip(
        video_intervals,
        audio_contributions,
    ):
        segment = _build_program_segment(
            video_interval=video_interval,
            audio_contributions=contributions,
        )
        if segments and _program_segments_can_merge(segments[-1], segment):
            segments[-1] = _merge_program_segments(segments[-1], segment)
        else:
            segments.append(segment)
    return tuple(segments)


def _build_scoped_program_segments(
    admission: _ProgramEvaluationAdmission,
    *,
    scope: _ProgramEvaluationScope,
) -> tuple[_ProgramSegment, ...]:
    if scope.mode is ProgramEvaluationMode.TIME:
        raise RuntimeError("TIME scope does not produce Program segments")
    video_intervals = _select_video_intervals(admission, scope=scope)
    audio_contributions = tuple(
        _select_audio_contributions_for_interval(
            admission,
            timeline_range=interval.timeline_range,
        )
        for interval in video_intervals
    )
    return _build_program_segments(
        video_intervals=video_intervals,
        audio_contributions=audio_contributions,
    )


def _main_caption_track(project: Project) -> Track | None:
    """Return the explicitly selected main Caption Track, if any."""

    track_id = project.sequence.main_caption_track_id
    if track_id is None:
        return None
    return project.timeline.get_track(track_id)


def _program_caption_layer(
    track: Track,
    cue: CaptionCue,
    *,
    timeline_range: TimeRange | None = None,
    frame_time: Time | None = None,
) -> ProgramCaptionLayer:
    caption = track.caption
    if caption is None:
        raise RuntimeError("caption layer requires a Caption Track payload")
    return ProgramCaptionLayer(
        track_id=track.id,
        cue_id=cue.id,
        language=caption.language,
        text=cue.text,
        style=caption.style,
        timeline_range=(
            cue.timeline_range if timeline_range is None else timeline_range
        ),
        frame_time=frame_time,
    )


def _caption_layer_at(
    admission: _ProgramEvaluationAdmission,
    *,
    at: Time,
) -> ProgramCaptionLayer | None:
    """Resolve the single visible cue of the main Caption Track at one frame."""

    track = _main_caption_track(admission.project)
    if track is None:
        return None
    cues = track.caption.cues_at(at)
    if not cues:
        return None
    edit_rate = admission.project.sequence.program_settings.edit_rate
    return _program_caption_layer(
        track,
        cues[0],
        frame_time=_frame_time_at(at, edit_rate),
    )


def _caption_layers_for_range(
    admission: _ProgramEvaluationAdmission,
    *,
    timeline_range: TimeRange,
) -> tuple[ProgramCaptionLayer, ...]:
    """Return main-Track cue spans clipped to one segment or range."""

    track = _main_caption_track(admission.project)
    if track is None:
        return ()
    layers: list[ProgramCaptionLayer] = []
    for cue in track.caption.cues:
        if not cue.timeline_range.overlaps(timeline_range):
            continue
        start = max(cue.start, timeline_range.start)
        end = min(cue.end, timeline_range.end)
        layers.append(
            _program_caption_layer(
                track,
                cue,
                timeline_range=TimeRange.from_start_end(start, end),
            )
        )
    return tuple(layers)


def _graphics_layers_at(
    admission: _ProgramEvaluationAdmission,
    *,
    at: Time,
) -> tuple[ProgramGraphicsLayer, ...]:
    """Resolve every visible Title/Graphic object at one Program frame.

    The result follows the visible Timeline Track order (lower index first), so it
    is also the program stacking order painted by the shared graphics stage.
    Graphics Tracks are independent of the media content and of the main Caption
    Track: a gap frame, a black canvas and a fully covered frame all resolve the
    same objects.
    """

    timeline = admission.project.timeline
    edit_rate = admission.project.sequence.program_settings.edit_rate
    frame_time = _frame_time_at(at, edit_rate)
    layers: list[ProgramGraphicsLayer] = []
    for track_index, track in enumerate(timeline.tracks):
        if track.graphics is None:
            continue
        for item in track.graphics.objects_at(at):
            layers.append(
                _program_graphics_layer(
                    track,
                    item,
                    track_index=track_index,
                    frame_time=frame_time,
                    project=admission.project,
                )
            )
    return tuple(layers)


def _graphics_layers_for_range(
    admission: _ProgramEvaluationAdmission,
    *,
    timeline_range: TimeRange,
) -> tuple[ProgramGraphicsLayer, ...]:
    """Resolve every Title/Graphic object overlapping one observed interval."""

    timeline = admission.project.timeline
    layers: list[ProgramGraphicsLayer] = []
    for track_index, track in enumerate(timeline.tracks):
        if track.graphics is None:
            continue
        for item in track.graphics.objects:
            if not item.timeline_range.overlaps(timeline_range):
                continue
            layers.append(
                _program_graphics_layer(
                    track,
                    item,
                    track_index=track_index,
                    project=admission.project,
                )
            )
    return tuple(layers)


def _program_graphics_layer(
    track: Track,
    item: GraphicsItem,
    *,
    track_index: int,
    frame_time: Time | None = None,
    project: object | None = None,
) -> ProgramGraphicsLayer:
    resource = None
    if isinstance(item, AnimationStickerObject):
        resource = project.get_animation_resource(item.resource_id)
    return ProgramGraphicsLayer(
        track_id=track.id,
        track_index=track_index,
        object_id=item.id,
        kind=item.kind,
        timeline_range=item.timeline_range,
        graphics=item,
        frame_time=frame_time,
        animation_resource=resource,
    )


def _build_full_program_semantics(
    admission: _ProgramEvaluationAdmission,
) -> _ProgramFullSemantics:
    scope = _build_program_evaluation_scope(admission)
    if scope.mode is not ProgramEvaluationMode.FULL:
        raise RuntimeError("full semantics require an admitted FULL query")
    segments = _build_scoped_program_segments(admission, scope=scope)
    return _ProgramFullSemantics(
        header=_build_program_header(admission),
        is_empty=admission.content_end == Time.zero(),
        segments=segments,
        caption_layers=(
            ()
            if admission.content_end == Time.zero()
            else _caption_layers_for_range(
                admission,
                timeline_range=TimeRange(
                    Time.zero(),
                    admission.content_end,
                ),
            )
        ),
        graphics_layers=(
            ()
            if admission.content_end == Time.zero()
            else _graphics_layers_for_range(
                admission,
                timeline_range=TimeRange(
                    Time.zero(),
                    admission.content_end,
                ),
            )
        ),
    )


def _build_range_program_semantics(
    admission: _ProgramEvaluationAdmission,
) -> _ProgramRangeSemantics:
    scope = _build_program_evaluation_scope(admission)
    if (
        scope.mode is not ProgramEvaluationMode.RANGE
        or admission.requested_range is None
    ):
        raise RuntimeError("range semantics require an admitted RANGE query")
    segments = _build_scoped_program_segments(admission, scope=scope)
    return _ProgramRangeSemantics(
        header=_build_program_header(admission),
        requested_range=admission.requested_range,
        segments=segments,
        caption_layers=_caption_layers_for_range(
            admission,
            timeline_range=admission.requested_range,
        ),
        graphics_layers=_graphics_layers_for_range(
            admission,
            timeline_range=admission.requested_range,
        ),
    )


def _build_instant_program_semantics(
    admission: _ProgramEvaluationAdmission,
) -> ProgramInstantSemantics:
    scope = _build_program_evaluation_scope(admission)
    if scope.mode is not ProgramEvaluationMode.TIME or scope.at is None:
        raise RuntimeError("instant semantics require an admitted TIME query")

    at = scope.at
    header = _build_program_header(admission)
    if admission.content_end == Time.zero():
        state = (
            ProgramTimeState.EMPTY
            if at == Time.zero()
            else ProgramTimeState.AFTER_EOS
        )
        return ProgramInstantSemantics(
            header=header,
            at=at,
            state=state,
            content_kind=None,
            video_layers=(),
            audio_contributions=(),
        )
    if at == admission.content_end:
        return ProgramInstantSemantics(
            header=header,
            at=at,
            state=ProgramTimeState.EOS,
            content_kind=None,
            video_layers=(),
            audio_contributions=(),
        )
    if at > admission.content_end:
        return ProgramInstantSemantics(
            header=header,
            at=at,
            state=ProgramTimeState.AFTER_EOS,
            content_kind=None,
            video_layers=(),
            audio_contributions=(),
        )

    video_layers = _select_instant_video_layers(admission, at=at)
    audio_contributions = _select_instant_audio(admission, at=at)
    caption_layer = _caption_layer_at(admission, at=at)
    graphics_layers = _graphics_layers_at(admission, at=at)
    if not video_layers and not audio_contributions:
        return ProgramInstantSemantics(
            header=header,
            at=at,
            state=ProgramTimeState.GAP,
            content_kind=ProgramContentKind.GAP,
            video_layers=(),
            audio_contributions=(),
            caption_layer=caption_layer,
            graphics_layers=graphics_layers,
        )

    if audio_contributions and video_layers:
        content_kind = ProgramContentKind.VIDEO_AUDIO
    elif video_layers:
        content_kind = ProgramContentKind.VIDEO_ONLY
    else:
        content_kind = ProgramContentKind.AUDIO_ONLY
    return ProgramInstantSemantics(
        header=header,
        at=at,
        state=ProgramTimeState.CONTENT,
        content_kind=content_kind,
        video_layers=video_layers,
        audio_contributions=audio_contributions,
        caption_layer=caption_layer,
        graphics_layers=graphics_layers,
    )


def _select_instant_video_layers(
    admission: _ProgramEvaluationAdmission,
    *,
    at: Time,
) -> tuple[ProgramInstantVideo, ...]:
    edit_rate = admission.project.sequence.program_settings.edit_rate
    frame_time = _frame_time_at(at, edit_rate)
    frame_duration = edit_rate.frame_duration
    frame_range = TimeRange(frame_time, frame_duration)
    layers: list[ProgramInstantVideo] = []
    for layer in _video_layers_at(
        admission.project,
        at=frame_time,
        timeline_range=frame_range,
    ):
        asset = admission.project.get_asset(layer.source.asset_id)
        stream = asset.get_stream(layer.source.stream_id)
        if not isinstance(stream, VideoStream):
            raise RuntimeError(
                "admitted Core video selection violated selection invariants"
            )
        source_time = layer.source_range.start
        sample_time, source_frame = _resolve_video_sample(
            stream,
            source_time=source_time,
            conform=layer.conform,
        )
        layers.append(
            ProgramInstantVideo(
                track_id=layer.track_id,
                clip_id=layer.clip_id,
                element_id=layer.element_id,
                source=layer.source,
                frame_time=frame_time,
                source_time=source_time,
                sample_time=sample_time,
                source_frame=source_frame,
                conform=layer.conform,
                transform=layer.transform,
                opacity=layer.opacity,
                blend_mode=layer.blend_mode,
                effects=layer.effects,
                color=layer.color,
                lut=layer.lut,
                transition_id=layer.transition_id,
                mix_weight=layer.mix_weight,
                fade_color=layer.fade_color,
            )
        )
    return tuple(layers)


def _all_video_layers(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> tuple[ProgramVideoLayer | ProgramInstantVideo, ...]:
    if isinstance(semantics, ProgramInstantSemantics):
        return semantics.video_layers
    return tuple(
        layer
        for segment in semantics.segments
        for layer in segment.video_layers
    )


def _semantics_contains_layer_composite(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> bool:
    if isinstance(semantics, ProgramInstantSemantics):
        return _layers_need_composite(semantics.video_layers)
    return any(
        _layers_need_composite(segment.video_layers)
        for segment in semantics.segments
    )


def _layers_need_composite(
    layers: tuple[ProgramVideoLayer | ProgramInstantVideo, ...],
) -> bool:
    """Return whether the instant needs the shared layer-composite capability.

    A non-Normal blend mode needs the blend path even for a single layer, so a
    consumer that only knows source-over cannot silently accept the Program.
    """

    return (
        len(layers) >= 2
        or any(layer.opacity < 1 for layer in layers)
        or any(layer.blend_mode is not ClipBlendMode.NORMAL for layer in layers)
    )


def _semantics_contains_effect_stack(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> bool:
    if isinstance(semantics, ProgramInstantSemantics):
        return any(layer.effects for layer in semantics.video_layers)
    return any(
        layer.effects
        for segment in semantics.segments
        for layer in segment.video_layers
    )


def _semantics_contains_color_grade(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> bool:
    """Whether any Program video layer carries a non-neutral Clip grade."""

    if isinstance(semantics, ProgramInstantSemantics):
        return any(not layer.color.is_neutral for layer in semantics.video_layers)
    return any(
        not layer.color.is_neutral
        for segment in semantics.segments
        for layer in segment.video_layers
    )


def _semantics_contains_creative_lut(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> bool:
    """Whether any Program video layer carries a creative LUT reference."""

    if isinstance(semantics, ProgramInstantSemantics):
        return any(layer.lut is not None for layer in semantics.video_layers)
    return any(
        layer.lut is not None
        for segment in semantics.segments
        for layer in segment.video_layers
    )


def _semantics_contains_transition(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> bool:
    if isinstance(semantics, ProgramInstantSemantics):
        return any(
            layer.transition_id is not None for layer in semantics.video_layers
        )
    return any(
        layer.transition_id is not None
        for segment in semantics.segments
        for layer in segment.video_layers
    )


def _selected_audio_requirements(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> tuple[ProgramSourceKey, ...]:
    if isinstance(semantics, ProgramInstantSemantics):
        return tuple(
            contribution.source
            for contribution in semantics.audio_contributions
        )
    return tuple(
        contribution.source
        for segment in semantics.segments
        for contribution in segment.audio_contributions
    )


def _semantics_contains_canonical_silence(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> bool:
    if isinstance(semantics, ProgramInstantSemantics):
        return semantics.state is ProgramTimeState.GAP or (
            semantics.state is ProgramTimeState.CONTENT
            and not semantics.audio_contributions
        )
    return any(not segment.audio_contributions for segment in semantics.segments)


def _semantics_contains_audio_mix(
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> bool:
    if isinstance(semantics, ProgramInstantSemantics):
        return len(semantics.audio_contributions) >= 2
    return any(
        len(segment.audio_contributions) >= 2
        for segment in semantics.segments
    )


def _segments_have_hard_cut(
    segments: tuple[_ProgramSegment, ...],
) -> bool:
    for left, right in zip(segments, segments[1:]):
        left_video = tuple(
            (layer.clip_id, layer.element_id, layer.source)
            for layer in left.video_layers
        )
        right_video = tuple(
            (layer.clip_id, layer.element_id, layer.source)
            for layer in right.video_layers
        )
        left_audio = tuple(
            (
                contribution.track_id,
                contribution.clip_id,
                contribution.element_id,
                contribution.source,
            )
            for contribution in left.audio_contributions
        )
        right_audio = tuple(
            (
                contribution.track_id,
                contribution.clip_id,
                contribution.element_id,
                contribution.source,
            )
            for contribution in right.audio_contributions
        )
        if left_video != right_video or left_audio != right_audio:
            return True
    return False


def _resolve_source(
    project: Project,
    source: ProgramSourceKey,
) -> tuple[Asset, VideoStream | AudioStream]:
    asset = project.get_asset(source.asset_id)
    stream = asset.get_stream(source.stream_id)
    expected_type = VideoStream if source.kind is StreamKind.VIDEO else AudioStream
    if not isinstance(stream, expected_type) or stream.kind is not source.kind:
        raise RuntimeError("admitted Program source key did not match Core source")
    return asset, stream


def _build_source_dependency(
    project: Project,
    source: ProgramSourceKey,
) -> ProgramSourceDependency:
    asset, stream = _resolve_source(project, source)
    if isinstance(stream, VideoStream):
        return ProgramSourceDependency(
            source=source,
            semantic_media_target=asset.semantic_media_target,
            binding=stream.binding,
            presentation_offset=stream.presentation_offset,
            declared_duration=stream.duration,
            frame_rate_mode=stream.frame_rate_mode,
            frame_rate=stream.frame_rate,
            declared_sample_rate=None,
            display_transform=stream.display_transform,
            media_revision_constraint=(
                ProgramMediaRevisionConstraint.MATCH_EXPECTED_MEDIA_BASELINE
            ),
            required_facts=_VIDEO_REQUIRED_FACTS,
            color_interpretation=project.get_color_interpretation(
                source.asset_id, source.stream_id
            ),
        )
    return ProgramSourceDependency(
        source=source,
        semantic_media_target=asset.semantic_media_target,
        binding=stream.binding,
        presentation_offset=stream.presentation_offset,
        declared_duration=stream.duration,
        frame_rate_mode=None,
        frame_rate=None,
        declared_sample_rate=stream.sample_rate,
        display_transform=None,
        media_revision_constraint=(
            ProgramMediaRevisionConstraint.MATCH_EXPECTED_MEDIA_BASELINE
        ),
        required_facts=_AUDIO_REQUIRED_FACTS,
        color_interpretation=None,
    )


def _collect_source_dependencies(
    project: Project,
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> tuple[ProgramSourceDependency, ...]:
    sources = tuple(
        layer.source for layer in _all_video_layers(semantics)
    ) + _selected_audio_requirements(semantics)
    return tuple(_build_source_dependency(project, source) for source in sources)


def _collect_capability_requirements(
    project: Project,
    semantics: _ProgramFullSemantics
    | ProgramInstantSemantics
    | _ProgramRangeSemantics,
) -> tuple[ProgramCapabilityRequirement, ...]:
    requirements: list[ProgramCapabilityRequirement] = [
        ProgramCapabilityRequirement(
            kind=ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND,
        )
    ]
    for layer in _all_video_layers(semantics):
        source = layer.source
        _, stream = _resolve_source(project, source)
        if not isinstance(stream, VideoStream):
            raise RuntimeError("selected Program video source was not a VideoStream")
        requirements.extend(
            (
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
                    source=source,
                ),
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM,
                    source=source,
                    conform=layer.conform,
                ),
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM,
                    source=source,
                    display_transform=stream.display_transform,
                ),
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM,
                    source=source,
                    transform=layer.transform,
                ),
            )
        )

    if isinstance(semantics, (_ProgramFullSemantics, _ProgramRangeSemantics)):
        if _segments_have_hard_cut(semantics.segments):
            requirements.append(
                ProgramCapabilityRequirement(
                    kind=ProgramCapabilityKind.VIDEO_HARD_CUT,
                )
            )

    if _semantics_contains_layer_composite(semantics):
        requirements.append(
            ProgramCapabilityRequirement(
                kind=ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE,
            )
        )
    if _semantics_contains_transition(semantics):
        requirements.append(
            ProgramCapabilityRequirement(
                kind=ProgramCapabilityKind.VIDEO_TRANSITION,
            )
        )
    if _semantics_contains_effect_stack(semantics):
        requirements.append(
            ProgramCapabilityRequirement(
                kind=ProgramCapabilityKind.VIDEO_EFFECT_STACK,
            )
        )
    if _semantics_contains_color_grade(semantics):
        requirements.append(
            ProgramCapabilityRequirement(
                kind=ProgramCapabilityKind.VIDEO_CLIP_COLOR_GRADE,
            )
        )
    if _semantics_contains_creative_lut(semantics):
        requirements.append(
            ProgramCapabilityRequirement(
                kind=ProgramCapabilityKind.VIDEO_CLIP_CREATIVE_LUT,
            )
        )

    for source in _selected_audio_requirements(semantics):
        requirements.append(
            ProgramCapabilityRequirement(
                kind=ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM,
                source=source,
            )
        )
    if _semantics_contains_audio_mix(semantics):
        requirements.append(
            ProgramCapabilityRequirement(
                kind=ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX,
            )
        )
    if _semantics_contains_canonical_silence(semantics):
        requirements.append(
            ProgramCapabilityRequirement(
                kind=ProgramCapabilityKind.CANONICAL_SILENCE,
            )
        )
    return tuple(requirements)


def _evaluate_program(
    project: object,
    *,
    correlation: ProgramInputCorrelation,
    query: ProgramEvaluationQuery,
) -> ProgramEvaluationResult:
    admission = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=query,
    )
    if not isinstance(admission, _ProgramEvaluationAdmission):
        return admission

    if isinstance(query, FullProgramQuery):
        semantics = _build_full_program_semantics(admission)
    elif isinstance(query, ProgramTimeQuery):
        semantics = _build_instant_program_semantics(admission)
    else:
        semantics = _build_range_program_semantics(admission)

    return ProgramEvaluationSuccess(
        correlation=correlation,
        query=query,
        semantics=semantics,
        source_dependencies=_collect_source_dependencies(
            admission.project,
            semantics,
        ),
        capability_requirements=_collect_capability_requirements(
            admission.project,
            semantics,
        ),
    )


def evaluate_full_program(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
) -> ProgramEvaluationResult:
    return _evaluate_program(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )


def evaluate_program_at(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
    at: Time,
) -> ProgramEvaluationResult:
    return _evaluate_program(
        project,
        correlation=correlation,
        query=ProgramTimeQuery(at=at),
    )


def evaluate_program_range(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
    request: ProgramRangeRequest,
) -> ProgramEvaluationResult:
    if not isinstance(request, ProgramRangeRequest):
        raise TypeError("request must be a ProgramRangeRequest")
    return _evaluate_program(
        project,
        correlation=correlation,
        query=request,
    )


def _core_graph_issue(error: CoreError) -> ProgramEvaluationIssue:
    path = (
        error.path
        if isinstance(error.path, str) and error.path.strip()
        else "project"
    )
    related_entity_ids = tuple(
        value
        for key in _CORE_RELATED_ENTITY_DETAIL_KEYS
        if isinstance((value := error.details.get(key)), str)
        and value.strip()
        and value != error.entity_id
    )
    return ProgramEvaluationIssue(
        code=ProgramInvalidCode.CORE_GRAPH_INVALID,
        path=path,
        entity_id=(
            error.entity_id
            if isinstance(error.entity_id, str) and error.entity_id.strip()
            else None
        ),
        related_entity_ids=related_entity_ids,
    )


def _validate_correlation(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
    project_snapshot: ProjectSemanticSnapshot,
) -> tuple[ProgramEvaluationIssue, ...]:
    issues: list[ProgramEvaluationIssue] = []
    if not _snapshots_match(correlation.project_snapshot, project_snapshot):
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.PROJECT_SNAPSHOT_MISMATCH,
                path="correlation.project_snapshot",
            )
        )

    for code, path, expected_id, actual_id in (
        (
            ProgramInvalidCode.PROJECT_ID_MISMATCH,
            "project.id",
            correlation.project_id,
            project.id,
        ),
        (
            ProgramInvalidCode.SEQUENCE_ID_MISMATCH,
            "sequence.id",
            correlation.sequence_id,
            project.sequence.id,
        ),
        (
            ProgramInvalidCode.GRAPH_ID_MISMATCH,
            "timeline.id",
            correlation.graph_id,
            project.sequence.timeline_id,
        ),
    ):
        if expected_id != actual_id:
            issues.append(
                ProgramEvaluationIssue(
                    code=code,
                    path=path,
                    expected_id=expected_id,
                    actual_id=actual_id,
                )
            )
    return tuple(issues)


def _snapshots_match(
    expected: ProjectSemanticSnapshot,
    actual: ProjectSemanticSnapshot,
) -> bool:
    return (
        expected.schema == actual.schema
        and expected.sha256 == actual.sha256
        and expected.normalized_bytes == actual.normalized_bytes
    )


def _validate_query(
    query: ProgramEvaluationQuery,
    *,
    content_end: Time,
) -> tuple[tuple[ProgramEvaluationIssue, ...], TimeRange | None]:
    if isinstance(query, FullProgramQuery):
        return (), None
    if isinstance(query, ProgramTimeQuery):
        if query.at < Time.zero():
            return (
                (
                    ProgramEvaluationIssue(
                        code=ProgramInvalidCode.NEGATIVE_TIME,
                        path="query.at",
                        at=query.at,
                    ),
                ),
                None,
            )
        return (), None

    issues: list[ProgramEvaluationIssue] = []
    if query.start < Time.zero():
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.NEGATIVE_TIME,
                path="query.start",
                at=query.start,
            )
        )

    if query.duration == Time.zero():
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_EMPTY,
                path="query.duration",
                at=query.duration,
            )
        )
        return tuple(issues), None
    if query.duration < Time.zero():
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_REVERSED,
                path="query.duration",
                at=query.duration,
            )
        )
        return tuple(issues), None

    requested_range = TimeRange(start=query.start, duration=query.duration)
    if content_end == Time.zero() or query.start >= content_end:
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_STARTS_AT_OR_AFTER_EOS,
                path="query.range",
                at=query.start,
                time_range=requested_range,
            )
        )
    elif requested_range.end > content_end:
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_CROSSES_EOS,
                path="query.range",
                at=content_end,
                time_range=requested_range,
            )
        )
    return tuple(issues), requested_range


def _scan_program_unknowns(
    project: Project,
) -> tuple[ProgramEvaluationIssue, ...]:
    issues: list[ProgramEvaluationIssue] = []
    _append_unknown_object(
        issues,
        value=project,
        expected_types=(Project,),
        path="project",
        entity_id=project.id,
    )

    sequence = project.sequence
    sequence_path = f"sequences.{sequence.id}"
    _append_unknown_object(
        issues,
        value=sequence,
        expected_types=(Sequence,),
        path=sequence_path,
        entity_id=sequence.id,
        related_entity_ids=(project.id,),
    )
    settings = sequence.program_settings
    settings_path = f"{sequence_path}.program_settings"
    _append_unknown_object(
        issues,
        value=settings,
        expected_types=(ProgramSettings,),
        path=settings_path,
        entity_id=sequence.id,
    )
    _append_unknown_object(
        issues,
        value=settings.edit_rate,
        expected_types=(FrameRate,),
        path=f"{settings_path}.edit_rate",
        entity_id=sequence.id,
    )
    _append_unknown_object(
        issues,
        value=settings.canvas,
        expected_types=(ProgramCanvas,),
        path=f"{settings_path}.canvas",
        entity_id=sequence.id,
    )

    for asset in project.assets:
        asset_path = f"assets.{asset.id}"
        _append_unknown_object(
            issues,
            value=asset,
            expected_types=(Asset,),
            path=asset_path,
            entity_id=asset.id,
            related_entity_ids=(project.id,),
        )
        for stream in asset.streams:
            stream_path = f"{asset_path}.streams.{stream.id}"
            _append_unknown_object(
                issues,
                value=stream,
                expected_types=(VideoStream, AudioStream),
                path=stream_path,
                entity_id=stream.id,
                related_entity_ids=(asset.id,),
            )
            _append_unknown_enum(
                issues,
                value=stream.kind,
                expected_type=StreamKind,
                known_members=_V0_1_STREAM_KINDS,
                path=f"{stream_path}.kind",
                entity_id=stream.id,
                related_entity_ids=(asset.id,),
            )
            if stream.duration is not None:
                _append_unknown_object(
                    issues,
                    value=stream.duration,
                    expected_types=(Time,),
                    path=f"{stream_path}.duration",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
            _append_unknown_object(
                issues,
                value=stream.presentation_offset,
                expected_types=(Time,),
                path=f"{stream_path}.presentation_offset",
                entity_id=stream.id,
                related_entity_ids=(asset.id,),
            )
            if stream.binding is not None:
                binding_path = f"{stream_path}.binding"
                _append_unknown_object(
                    issues,
                    value=stream.binding,
                    expected_types=(ContainerStreamBinding,),
                    path=binding_path,
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
                _append_unknown_enum(
                    issues,
                    value=stream.binding.kind,
                    expected_type=StreamKind,
                    known_members=_V0_1_STREAM_KINDS,
                    path=f"{binding_path}.kind",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
            if isinstance(stream, VideoStream):
                _append_unknown_enum(
                    issues,
                    value=stream.frame_rate_mode,
                    expected_type=VideoFrameRateMode,
                    known_members=_V0_1_VIDEO_FRAME_RATE_MODES,
                    path=f"{stream_path}.frame_rate_mode",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
                if stream.frame_rate is not None:
                    _append_unknown_object(
                        issues,
                        value=stream.frame_rate,
                        expected_types=(FrameRate,),
                        path=f"{stream_path}.frame_rate",
                        entity_id=stream.id,
                        related_entity_ids=(asset.id,),
                    )
                _append_unknown_object(
                    issues,
                    value=stream.display_transform,
                    expected_types=(VideoDisplayTransform,),
                    path=f"{stream_path}.display_transform",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )

    timeline = project.timeline
    timeline_path = f"timelines.{timeline.id}"
    _append_unknown_object(
        issues,
        value=timeline,
        expected_types=(Timeline,),
        path=timeline_path,
        entity_id=timeline.id,
        related_entity_ids=(sequence.id,),
    )
    for track in timeline.tracks:
        track_path = f"{timeline_path}.tracks.{track.id}"
        _append_unknown_object(
            issues,
            value=track,
            expected_types=(Track,),
            path=track_path,
            entity_id=track.id,
            related_entity_ids=(timeline.id,),
        )
        _append_unknown_enum(
            issues,
            value=track.kind,
            expected_type=TrackKind,
            known_members=_V0_1_TRACK_KINDS,
            path=f"{track_path}.kind",
            entity_id=track.id,
            related_entity_ids=(timeline.id,),
        )
        for item in track.items:
            item_path = f"{track_path}.items.{item.id}"
            _append_unknown_object(
                issues,
                value=item,
                expected_types=(Clip,),
                path=item_path,
                entity_id=item.id,
                related_entity_ids=(track.id,),
            )
            _scan_item_value_objects(
                issues,
                item=item,
                path=item_path,
                track_id=track.id,
            )
    return tuple(issues)


def _scan_item_value_objects(
    issues: list[ProgramEvaluationIssue],
    *,
    item: Clip,
    path: str,
    track_id: str,
) -> None:
    _scan_time_range(
        issues,
        value=item.timeline_range,
        path=f"{path}.timeline_range",
        entity_id=item.id,
        related_entity_ids=(track_id,),
    )
    for element in item.elements:
        element_path = f"{path}.elements.{element.id}"
        _scan_time_range(
            issues,
            value=element.clip_range,
            path=f"{element_path}.clip_range",
            entity_id=element.id,
            related_entity_ids=(track_id, item.id),
        )
        if isinstance(element, (VideoElement, AudioElement)):
            _scan_time_range(
                issues,
                value=element.source_range,
                path=f"{element_path}.source_range",
                entity_id=element.id,
                related_entity_ids=(track_id, item.id),
            )
            _append_unknown_enum(
                issues,
                value=element.conform,
                expected_type=ConformPolicy,
                known_members=_V0_1_CONFORM_POLICIES,
                path=f"{element_path}.conform",
                entity_id=element.id,
                related_entity_ids=(track_id, item.id),
            )


def _scan_time_range(
    issues: list[ProgramEvaluationIssue],
    *,
    value: TimeRange,
    path: str,
    entity_id: str,
    related_entity_ids: tuple[str, ...],
) -> None:
    _append_unknown_object(
        issues,
        value=value,
        expected_types=(TimeRange,),
        path=path,
        entity_id=entity_id,
        related_entity_ids=related_entity_ids,
    )
    _append_unknown_object(
        issues,
        value=value.start,
        expected_types=(Time,),
        path=f"{path}.start",
        entity_id=entity_id,
        related_entity_ids=related_entity_ids,
    )
    _append_unknown_object(
        issues,
        value=value.duration,
        expected_types=(Time,),
        path=f"{path}.duration",
        entity_id=entity_id,
        related_entity_ids=related_entity_ids,
    )


def _append_unknown_object(
    issues: list[ProgramEvaluationIssue],
    *,
    value: object,
    expected_types: tuple[type[object], ...],
    path: str,
    entity_id: str,
    related_entity_ids: tuple[str, ...] = (),
) -> None:
    if type(value) in expected_types:
        return
    issues.append(
        ProgramEvaluationIssue(
            code=ProgramUnknownCode.UNRECOGNIZED_CORE_OBJECT,
            path=path,
            entity_id=entity_id,
            related_entity_ids=related_entity_ids,
        )
    )


def _append_unknown_enum(
    issues: list[ProgramEvaluationIssue],
    *,
    value: object,
    expected_type: type[object],
    known_members: tuple[object, ...],
    path: str,
    entity_id: str,
    related_entity_ids: tuple[str, ...] = (),
) -> None:
    if type(value) is expected_type and any(
        value is member for member in known_members
    ):
        return
    issues.append(
        ProgramEvaluationIssue(
            code=ProgramUnknownCode.UNRECOGNIZED_CORE_ENUM,
            path=path,
            entity_id=entity_id,
            related_entity_ids=related_entity_ids,
        )
    )
