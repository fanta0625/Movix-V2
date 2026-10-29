"""Final Element-level Program contribution algorithms (``OPEN-087``).

Owner: ``movix.program``. This module owns the **final** contribution algorithms
for the composite model: candidate boundaries, video layer selection, audio
contribution selection, exact source mapping and contribution merging — all
keyed by the real Core ``Element.id``.

Staging and the plug-in point: ``movix.program`` still evaluates the v0.4
``Project`` graph, whose ``ProgramVideoSpan`` / ``ProgramAudioSpan`` carry only
``(track_id, clip_id)``. Making ``element_id`` mandatory on those public DTOs
also changes the language-independent Program vector format (Program §20), so
the DTO/evaluator/vector swap belongs to the **atomic wiring batch**. Until then
this module is the algorithm the final evaluator will call at exactly these
places:

* admission boundary collection -> :func:`collect_boundaries`;
* ``_select_top_visible_video`` -> :func:`select_visible_video`;
* ``_select_video_intervals`` -> :func:`video_contribution`;
* ``_select_audio_contributions_for_interval`` ->
  :func:`select_audio_contributions`;
* ``_program_video_spans_can_merge`` -> :func:`sequence_video_contributions`;
* ``_program_audio_contributions_can_merge`` ->
  :func:`sequence_audio_contributions` (per-contributor merge in the canonical
  Track/Clip/Element order).

Captions are no longer an unsupported Program content kind: a ``CAPTION`` Track
owns cues instead of Clips and is projected as ``ProgramCaptionLayer`` (see the
Caption Contract), so the retired ``subtitle_unsupported_targets`` scan has no
successor in this module.

Coordinates: ``Element.source_range`` is **stream-local** (Core §15.5) and
``Element.clip_range`` is the local offset inside the Clip container. An
Element's absolute program range is
``clip.timeline_range.start + clip_range.start`` .. ``+ clip_range.end``.
:func:`presentation_source_range` is the only place ``presentation_offset`` is
added, and it is added exactly once.

Identity here is always the Core ``Element.id``: no Element ID is invented and
no compatibility adapter exists, so Detach keeps Element identity value for
value (``TE-REQ-149``).

Dependency note: this module imports the public composite Core types from
``movix.core``; no private module path or compatibility adapter is used.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from movix.core import CoreError, ErrorCode, Time, TimeRange
from movix.core import (
    AudioElement,
    ClipAudioFade,
    Clip,
    ClipBlendMode,
    ClipColorAdjustments,
    ClipCompositing,
    ClipCreativeLut,
    ClipEffect,
    ClipTransform,
    Project,
    Track,
    TrackKind,
    Transition,
    TransitionColor,
    TransitionKind,
    VideoElement,
    absolute_element_range,
    element_played_source_range,
    transition_program_range,
    transition_required_handles,
)
from .models import AudioFadeEnvelope

__all__ = (
    "ElementAudioContribution",
    "ElementContributionKey",
    "ElementVideoContribution",
    "ProgramTransitionContext",
    "VisibleVideoLayer",
    "SegmentedElementProgram",
    "collect_boundaries",
    "merge_audio_contributions",
    "merge_video_contributions",
    "sequence_audio_contributions",
    "sequence_video_contributions",
    "presentation_source_range",
    "select_audio_contributions",
    "select_video_layers",
    "segment_element_program",
    "transition_contexts",
    "transition_layer_weights",
    "video_contribution",
)

_ZERO = Time.zero()


@dataclass(frozen=True, slots=True)
class ElementContributionKey:
    """Identity of one media contribution: the Element, never the Clip alone."""

    track_id: str
    clip_id: str
    element_id: str
    asset_id: str
    stream_id: str


@dataclass(frozen=True, slots=True)
class ElementVideoContribution:
    key: ElementContributionKey
    timeline_range: TimeRange
    source_range: TimeRange
    conform: object
    transform: ClipTransform
    opacity: Fraction
    blend_mode: ClipBlendMode
    effects: tuple[ClipEffect, ...] = ()
    speed: Fraction = Fraction(1)
    hold: bool = False


@dataclass(frozen=True, slots=True)
class ElementAudioContribution:
    key: ElementContributionKey
    timeline_range: TimeRange
    source_range: TimeRange
    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None
    fade: AudioFadeEnvelope | None = None
    speed: Fraction = Fraction(1)
    effects: AudioElementEffects | None = None


@dataclass(frozen=True, slots=True)
class VisibleVideoLayer:
    """One video Element at one instant, with its Clip-local parameters.

    ``source_start`` is the stream-local source position at ``anchor_time``, so
    an interval starting at that instant maps to it directly. ``order`` is the
    canonical bottom-to-top key ``(track index, element index)``.
    """

    key: ElementContributionKey
    order: tuple[int, int]
    absolute_range: TimeRange
    anchor_time: Time
    source_start: Time
    conform: object
    transform: ClipTransform
    opacity: Fraction
    blend_mode: ClipBlendMode
    effects: tuple[ClipEffect, ...] = ()
    color: ClipColorAdjustments = ClipColorAdjustments()
    lut: ClipCreativeLut | None = None
    speed: Fraction = Fraction(1)
    hold_source_duration: Time | None = None


@dataclass(frozen=True, slots=True)
class ProgramTransitionContext:
    """One Timeline transition resolved to exact Clip/Element source mapping.

    ``timeline_range`` is the exact Sequence-frame transition window. The
    outgoing/incoming visible Element ranges are the Clips' own boundaries; a
    Cross Dissolve deliberately maps the outgoing layer beyond its visible end
    and the incoming layer before its visible start through the admitted
    handles.
    """

    transition: Transition
    timeline_range: TimeRange
    track_index: int
    left_clip: Clip
    right_clip: Clip | None
    left_video: VideoElement
    right_video: VideoElement | None
    left_absolute: TimeRange
    right_absolute: TimeRange | None
    pre_frames: int
    post_frames: int

    @property
    def is_two_clip(self) -> bool:
        return self.transition.kind is TransitionKind.CROSS_DISSOLVE

    @property
    def edge_start(self) -> bool:
        return self.transition.kind is TransitionKind.FADE_FROM_COLOR


def _frame_index(at: Time, rate: object) -> int:
    """Floor an exact Program time onto the Sequence edit-frame grid."""

    position = at.to_fraction() * (
        Fraction(rate.numerator, rate.denominator)
    )
    return position.numerator // position.denominator


def transition_contexts(
    project: Project,
) -> tuple[ProgramTransitionContext, ...]:
    """Resolve every persistent transition to its exact Program geometry.

    Raises a typed Core error when a transition no longer binds the graph or
    needs unprovable source handles; Program must block rather than guess.
    """

    resolved = _require_project(project)
    rate = resolved.sequence.program_settings.edit_rate
    contexts: list[ProgramTransitionContext] = []
    track_indices = {
        track.id: index
        for index, track in enumerate(resolved.timeline.tracks)
    }
    for transition in resolved.timeline.transitions:
        track_index = track_indices.get(transition.track_id)
        if track_index is None:
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Transition references a missing Track",
                entity_id=transition.track_id,
            )
        track = resolved.timeline.tracks[track_index]
        left = track.get_clip(transition.left_clip_id)
        if not left.video_elements:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Transition target Clip has no video element",
                entity_id=left.id,
            )
        left_video = left.video_elements[0]
        left_absolute = absolute_element_range(left, left_video)
        right = None
        right_video = None
        right_absolute = None
        pre = 0
        post = 0
        if transition.is_two_clip:
            assert transition.right_clip_id is not None
            right = track.get_clip(transition.right_clip_id)
            if not right.video_elements:
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Transition incoming Clip has no video element",
                    entity_id=right.id,
                )
            right_video = right.video_elements[0]
            right_absolute = absolute_element_range(right, right_video)
            pre, post = transition_required_handles(transition)
        timeline_range = transition_program_range(resolved, transition)
        if not (rate.is_aligned(timeline_range.start)
                and rate.is_aligned(timeline_range.end)):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Transition range must align to the Sequence edit rate",
                entity_id=transition.id,
            )
        # The exact source mapping must stay in the stream-local domain. An
        # unknown declared duration stays unproven here and is rejected by the
        # consumer media admission; a provable miss is a hard Core rejection.
        left_asset = resolved.get_asset(left_video.asset_id)
        left_stream = left_asset.get_stream(left_video.stream_id)
        if post > 0 and left_stream.duration is not None:
            extension = Time.seconds(
                Time.frames(post, rate).to_fraction() * left.speed
            )
            if (
                element_played_source_range(left, left_video).end + extension
                > left_stream.duration
            ):
                raise CoreError(
                    ErrorCode.SOURCE_OUT_OF_BOUNDS,
                    "Cross Dissolve outgoing handles exceed the source",
                    entity_id=transition.id,
                    details={"side": "left", "required_frames": post},
                )
        if right is not None and right_video is not None and pre > 0:
            right_asset = resolved.get_asset(right_video.asset_id)
            right_stream = right_asset.get_stream(right_video.stream_id)
            pre_duration = Time.seconds(
                Time.frames(pre, rate).to_fraction() * right.speed
            )
            if right_video.source_range.start < pre_duration:
                raise CoreError(
                    ErrorCode.SOURCE_OUT_OF_BOUNDS,
                    "Cross Dissolve incoming handles precede the source",
                    entity_id=transition.id,
                    details={"side": "right", "required_frames": pre},
                )
            if (
                right_stream.duration is not None
                and right_video.source_range.end > right_stream.duration
            ):
                raise CoreError(
                    ErrorCode.SOURCE_OUT_OF_BOUNDS,
                    "Transition source range exceeds the stream duration",
                    entity_id=transition.id,
                )
        contexts.append(
            ProgramTransitionContext(
                transition=transition,
                timeline_range=timeline_range,
                track_index=track_index,
                left_clip=left,
                right_clip=right,
                left_video=left_video,
                right_video=right_video,
                left_absolute=left_absolute,
                right_absolute=right_absolute,
                pre_frames=pre,
                post_frames=post,
            )
        )
    return tuple(contexts)


def transition_layer_weights(
    context: ProgramTransitionContext,
    *,
    at: Time,
    edit_rate: object,
) -> tuple[Fraction, Fraction | None]:
    """Return ``(left_weight, right_weight)`` for a Cross Dissolve.

    The right weight is ``None`` for a one-sided Fade. Weights are exact
    fractions and sum to one for a Cross Dissolve.
    """

    frame_index = _frame_index(at, edit_rate) - _frame_index(
        context.timeline_range.start, edit_rate
    )
    frames = context.transition.duration_frames
    progress = Fraction(frame_index, frames)
    if context.is_two_clip:
        return 1 - progress, progress
    if context.transition.kind is TransitionKind.FADE_TO_COLOR:
        return Fraction(frames - frame_index, frames), None
    return progress, None


def _require_project(project: object) -> Project:
    if not isinstance(project, Project):
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Element contribution evaluation requires a Project",
            details={"project_type": type(project).__name__},
        )
    return project


def _key(
    track: Track,
    clip: Clip,
    element: AudioElement | VideoElement,
) -> ElementContributionKey:
    return ElementContributionKey(
        track_id=track.id,
        clip_id=clip.id,
        element_id=element.id,
        asset_id=element.asset_id,
        stream_id=element.stream_id,
    )


def collect_boundaries(
    project: Project,
    *,
    scope: TimeRange,
) -> tuple[Time, ...]:
    """Every instant where a video layer or audio contribution can change.

    Container starts/ends and Element absolute starts/ends are all candidates,
    because an Element's own ``clip_range`` may begin or end inside its Clip
    (delayed, short, or inner-gap content). Sorted, de-duplicated, clipped to
    ``scope``.
    """

    resolved = _require_project(project)
    if not isinstance(scope, TimeRange):
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "scope must be a TimeRange",
        )
    points: set[Time] = {scope.start, scope.end}
    rate = resolved.sequence.program_settings.edit_rate
    for context in transition_contexts(resolved):
        points.add(context.timeline_range.start)
        points.add(context.timeline_range.end)
        for frame in range(1, context.transition.duration_frames):
            points.add(
                context.timeline_range.start
                + Time.frames(frame, rate)
            )
    for clip in resolved.timeline.clips:
        if clip.timeline_range.overlaps(scope):
            points.add(clip.timeline_range.start)
            points.add(clip.timeline_range.end)
        for element in clip.elements:
            absolute = absolute_element_range(clip, element)
            if absolute.overlaps(scope):
                points.add(absolute.start)
                points.add(absolute.end)
        for effect in clip.effects:
            if effect.active_range is not None:
                points.add(clip.timeline_range.start + effect.active_range.start)
                points.add(clip.timeline_range.start + effect.active_range.end)
        _add_animation_frame_boundaries(
            clip, scope=scope, rate=rate, points=points
        )
    return tuple(
        sorted(point for point in points if scope.start <= point <= scope.end)
    )


def _add_animation_frame_boundaries(
    clip: Clip,
    *,
    scope: TimeRange,
    rate: object,
    points: set[Time],
) -> None:
    """Add one boundary per edit frame inside every animated segment span.

    An animated parameter varies continuously, so a segment that carries a
    single evaluated value must not span more than one edit frame. Boundaries
    are added only between the first and last keyframe of each track, where the
    value can actually change, and only inside the query scope; outside that
    span the value is constant and the usual segment merge applies.
    """

    compositing = clip.compositing
    if compositing is None or compositing.animation is None:
        return
    for parameter in compositing.animation.parameters():
        track = compositing.animation.track(parameter)
        if track is None:
            continue
        first = clip.timeline_range.start + track.keyframes[0].time
        last = clip.timeline_range.start + track.keyframes[-1].time
        if last <= first:
            continue
        low = first if first > scope.start else scope.start
        high = last if last < scope.end else scope.end
        if low > high:
            continue
        index = _frame_index(low, rate)
        if Time.frames(index, rate) < low:
            index += 1
        while True:
            point = Time.frames(index, rate)
            if point > high:
                break
            points.add(point)
            index += 1


def _compositing_for_clip(clip: Clip) -> ClipCompositing:
    compositing = clip.compositing
    if not isinstance(compositing, ClipCompositing):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "video contribution requires Clip compositing",
            entity_id=clip.id,
        )
    return compositing


def select_video_layers(
    project: Project,
    *,
    at: Time,
) -> tuple[VisibleVideoLayer, ...]:
    """Every overlapping video Element at ``at``, bottom-to-top.

    Layer order is ``(track index, element index)`` ascending with the last one
    on top. Each layer carries the owning Clip's static ``ClipCompositing``
    parameters. Only a video Element whose own ``clip_range`` contains ``at``
    contributes, so an inner container gap never extends the picture.
    """

    resolved = _require_project(project)
    if not isinstance(at, Time) or at < _ZERO:
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Program instant must be a non-negative Time",
            details={"at": repr(at)},
        )
    layers: list[VisibleVideoLayer] = []
    for track_index, track in enumerate(resolved.timeline.tracks):
        if track.kind is not TrackKind.MEDIA:
            continue
        for item in track.items:
            if not item.timeline_range.contains(at):
                continue
            compositing: ClipCompositing | None = None
            for element_index, element in enumerate(item.elements):
                if not isinstance(element, VideoElement):
                    continue
                absolute = absolute_element_range(item, element)
                if not absolute.contains(at):
                    continue
                if compositing is None:
                    compositing = _compositing_for_clip(item)
                local_time = at - item.timeline_range.start
                layers.append(
                    VisibleVideoLayer(
                        key=_key(track, item, element),
                        order=(track_index, element_index),
                        absolute_range=absolute,
                        anchor_time=at,
                        source_start=(
                            element.source_range.start
                            + item.source_offset_at(at - absolute.start)
                        ),
                        conform=element.conform,
                        speed=item.speed,
                        hold_source_duration=(
                            element.source_range.duration
                            if item.is_freeze
                            else None
                        ),
                        transform=compositing.evaluate_transform(local_time),
                        opacity=compositing.evaluate_opacity(local_time),
                        blend_mode=compositing.blend_mode,
                        effects=tuple(
                            effect
                            for effect in item.effects
                            if effect.active_at(local_time)
                        ),
                        color=(
                            item.color
                            if item.color is not None
                            else ClipColorAdjustments()
                        ),
                        lut=item.lut,
                    )
                )
    layers.sort(key=lambda layer: layer.order)
    return tuple(layers)


def video_contribution(
    selection: VisibleVideoLayer,
    *,
    timeline_range: TimeRange,
) -> ElementVideoContribution:
    """Build one interval video contribution from a layer selection.

    The stream-local source window continues from the anchor, so a delayed or
    short video Element keeps its own mapping.
    """

    if not isinstance(selection, VisibleVideoLayer):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "video_contribution requires a VisibleVideoLayer",
        )
    if not isinstance(timeline_range, TimeRange):
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "timeline_range must be a TimeRange",
        )
    is_hold = selection.hold_source_duration is not None
    if is_hold:
        assert selection.hold_source_duration is not None
        source_range = TimeRange(
            start=selection.source_start,
            duration=selection.hold_source_duration,
        )
    else:
        source_range = TimeRange(
            start=(
                selection.source_start
                + Time.seconds(
                    (timeline_range.start - selection.anchor_time).to_fraction()
                    * selection.speed
                )
            ),
            duration=Time.seconds(
                timeline_range.duration.to_fraction() * selection.speed
            ),
        )
    return ElementVideoContribution(
        key=selection.key,
        timeline_range=timeline_range,
        source_range=source_range,
        conform=selection.conform,
        transform=selection.transform,
        opacity=selection.opacity,
        blend_mode=selection.blend_mode,
        effects=selection.effects,
        speed=selection.speed,
        hold=is_hold,
    )


def select_audio_contributions(
    project: Project,
    *,
    timeline_range: TimeRange,
) -> tuple[ElementAudioContribution, ...]:
    """Every audible audio Element **covering** ``timeline_range``.

    One Clip with several Audio Elements produces one contribution per Element;
    nothing is de-duplicated or overwritten by a shared ``clip_id``. An Element
    contributes only while its own half-open absolute range covers the whole
    queried interval, so a delayed or short Element simply drops out of the
    intervals it does not reach. Filtering combines Element ``muted`` with Track
    ``muted``/``soloed`` using the existing rule: solo (when any Track is soloed)
    restricts to soloed Tracks, and Track mute always wins.
    """

    resolved = _require_project(project)
    if not isinstance(timeline_range, TimeRange):
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "timeline_range must be a TimeRange",
        )
    timeline = resolved.timeline
    solo_active = any(track.soloed for track in timeline.tracks)
    contributions: list[ElementAudioContribution] = []
    for track in timeline.tracks:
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
                if (
                    absolute.start > timeline_range.start
                    or absolute.end < timeline_range.end
                ):
                    continue
                contributions.append(
                    ElementAudioContribution(
                        key=_key(track, item, element),
                        level_db=element.mix.level_db + track.audio_level_db,
                        channels=element.mix.channels,
                        fade=_program_audio_fade(item),
                        effects=element.mix.active_effects,
                        timeline_range=timeline_range,
                        source_range=TimeRange(
                            start=(
                                element.source_range.start
                                + item.source_offset_at(
                                    timeline_range.start - absolute.start
                                )
                            ),
                            duration=Time.seconds(
                                timeline_range.duration.to_fraction()
                                * item.speed
                            ),
                        ),
                        speed=item.speed,
                    )
                )
    return tuple(contributions)


def _program_audio_fade(clip: object) -> AudioFadeEnvelope | None:
    """Resolve one Clip's persistent audio fade to its program anchors.

    Every Audio Element of a composite Clip shares this one Clip-owned envelope,
    so a Clip never gets one fade pair per member. A Clip without a fade yields
    ``None`` and the shared DSP applies no envelope.
    """

    fade = getattr(clip, "audio_fade", None)
    if not isinstance(fade, ClipAudioFade):
        return None
    return AudioFadeEnvelope(fade=fade, clip_range=clip.timeline_range)


def presentation_source_range(
    project: Project,
    contribution: ElementVideoContribution | ElementAudioContribution,
) -> TimeRange:
    """Re-express a stream-local ``source_range`` in Asset presentation time.

    This is the only place ``presentation_offset`` is applied, and it is applied
    once. Consumers that decode media use it; the contribution itself keeps the
    stream-local coordinate.
    """

    resolved = _require_project(project)
    asset = resolved.get_asset(contribution.key.asset_id)
    stream = asset.get_stream(contribution.key.stream_id)
    offset = getattr(stream, "presentation_offset", None)
    if not isinstance(offset, Time):
        raise CoreError(
            ErrorCode.INVALID_STREAM_BINDING,
            "Contribution stream has no presentation offset",
            entity_id=contribution.key.stream_id,
        )
    return TimeRange(
        start=contribution.source_range.start + offset,
        duration=contribution.source_range.duration,
    )


def _merge(
    left: ElementVideoContribution | ElementAudioContribution,
    right: ElementVideoContribution | ElementAudioContribution,
) -> ElementVideoContribution | ElementAudioContribution | None:
    if type(left) is not type(right):
        return None
    if left.key != right.key:
        return None
    if left.timeline_range.end != right.timeline_range.start:
        return None
    if left.source_range.end != right.source_range.start:
        return None
    if left.speed != right.speed:
        return None
    merged_range = TimeRange.from_start_end(
        left.timeline_range.start,
        right.timeline_range.end,
    )
    merged_source = TimeRange.from_start_end(
        left.source_range.start,
        right.source_range.end,
    )
    if isinstance(left, ElementVideoContribution):
        assert isinstance(right, ElementVideoContribution)
        if (
            left.transform != right.transform
            or left.opacity != right.opacity
            or left.blend_mode != right.blend_mode
            or left.effects != right.effects
        ):
            return None
        return ElementVideoContribution(
            key=left.key,
            timeline_range=merged_range,
            source_range=merged_source,
            conform=left.conform,
            transform=left.transform,
            opacity=left.opacity,
            blend_mode=left.blend_mode,
            effects=left.effects,
            speed=left.speed,
            hold=left.hold,
        )
    assert isinstance(right, ElementAudioContribution)
    if (
        left.level_db != right.level_db
        or left.channels != right.channels
        or left.effects != right.effects
    ):
        return None
    return ElementAudioContribution(
        key=left.key,
        timeline_range=merged_range,
        source_range=merged_source,
        level_db=left.level_db,
        channels=left.channels,
        speed=left.speed,
        effects=left.effects,
    )


def merge_video_contributions(
    left: ElementVideoContribution,
    right: ElementVideoContribution,
) -> ElementVideoContribution | None:
    """Merge two adjacent video contributions of the *same* Element."""

    merged = _merge(left, right)
    assert merged is None or isinstance(merged, ElementVideoContribution)
    return merged


def merge_audio_contributions(
    left: ElementAudioContribution,
    right: ElementAudioContribution,
) -> ElementAudioContribution | None:
    """Merge two adjacent audio contributions of the *same* Element."""

    merged = _merge(left, right)
    assert merged is None or isinstance(merged, ElementAudioContribution)
    return merged


def sequence_video_contributions(
    contributions: Sequence[ElementVideoContribution],
) -> tuple[ElementVideoContribution, ...]:
    """Order video contributions as a **time sequence** and merge neighbours.

    Video is a single visible-picture timeline, so the output is strictly
    time-ordered: an ``A -> B -> A`` occlusion yields three spans and the two
    ``A`` parts are **never** merged across ``B``. Merging only ever joins two
    immediately consecutive same-Element spans.
    """

    ordered = sorted(
        contributions,
        key=lambda item: item.timeline_range.start.to_fraction(),
    )
    merged: list[ElementVideoContribution] = []
    for contribution in ordered:
        if merged:
            joined = merge_video_contributions(merged[-1], contribution)
            if joined is not None:
                merged[-1] = joined
                continue
        merged.append(contribution)
    return tuple(merged)


def element_contributor_order(
    project: Project,
) -> dict[ElementContributionKey, tuple[int, int, int]]:
    """Canonical audio contributor order: ``(track, clip, element)`` indices.

    This is the Program owner's existing ordering rule — Track order in
    ``timeline.tracks``, then Clip order in ``track.items``, then Element order
    in ``clip.elements`` — expressed for Element contributions.
    """

    resolved = _require_project(project)
    order: dict[ElementContributionKey, tuple[int, int, int]] = {}
    for track_index, track in enumerate(resolved.timeline.tracks):
        for clip_index, clip in enumerate(track.items):
            for element_index, element in enumerate(clip.elements):
                if isinstance(element, (AudioElement, VideoElement)):
                    order[
                        ElementContributionKey(
                            track_id=track.id,
                            clip_id=clip.id,
                            element_id=element.id,
                            asset_id=element.asset_id,
                            stream_id=element.stream_id,
                        )
                    ] = (track_index, clip_index, element_index)
    return order


def sequence_audio_contributions(
    project: Project,
    contributions: Sequence[ElementAudioContribution],
) -> tuple[ElementAudioContribution, ...]:
    """Merge audio **per contributor** and emit the canonical Program order.

    Audio Elements are parallel contributors, so one Element's segments may be
    interleaved with another Element's segments in the segmented result. Merging
    is therefore grouped per Element, while the final order follows the Program
    owner's rule (Track, then Clip, then Element), with each Element's spans in
    time order. "Deterministic" alone is not the contract.
    """

    order = element_contributor_order(project)

    def _sort_key(item: ElementAudioContribution):
        return (
            order.get(item.key, (len(order), 0, 0)),
            item.timeline_range.start.to_fraction(),
        )

    # Sort first, merge second: only then are one Element's spans adjacent and
    # in time order, so a single pass joins exactly the contiguous same-Element
    # neighbours. Merging during input scan would make the result depend on the
    # caller's segment order.
    merged: list[ElementAudioContribution] = []
    for contribution in sorted(contributions, key=_sort_key):
        if merged:
            joined = merge_audio_contributions(merged[-1], contribution)
            if joined is not None:
                merged[-1] = joined
                continue
        merged.append(contribution)
    return tuple(merged)


@dataclass(frozen=True, slots=True)
class SegmentedElementProgram:
    """Video and audio contributions of one scope, already segmented and merged."""

    video: tuple[ElementVideoContribution, ...]
    audio: tuple[ElementAudioContribution, ...]


def segment_element_program(
    project: Project,
    *,
    scope: TimeRange,
) -> SegmentedElementProgram:
    """Segment ``scope`` at :func:`collect_boundaries` and select per segment.

    This is the shape the final evaluator must use. Contribution selection
    requires an Element to cover the whole queried interval, so querying the
    whole Clip container would silently drop a delayed or short Element. Walking
    the boundary segments instead makes every Element contribute exactly over
    its own absolute range, and the per-segment results are then merged only
    across the same Element.
    """

    resolved = _require_project(project)
    boundaries = collect_boundaries(resolved, scope=scope)
    video: list[ElementVideoContribution] = []
    audio: list[ElementAudioContribution] = []
    for start, end in zip(boundaries, boundaries[1:]):
        segment = TimeRange.from_start_end(start, end)
        for selection in select_video_layers(resolved, at=start):
            video.append(
                video_contribution(selection, timeline_range=segment)
            )
        audio.extend(
            select_audio_contributions(resolved, timeline_range=segment)
        )
    return SegmentedElementProgram(
        video=sequence_video_contributions(video),
        audio=sequence_audio_contributions(resolved, audio),
    )
