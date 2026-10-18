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
  Track/Clip/Element order);
* ``_scan_program_unsupported`` -> :func:`subtitle_unsupported_targets`.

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
    Clip,
    ClipBlendMode,
    ClipCompositing,
    ClipTransform,
    Project,
    SubtitleElement,
    Track,
    TrackKind,
    VideoElement,
    absolute_element_range,
)

__all__ = (
    "ElementAudioContribution",
    "ElementContributionKey",
    "ElementVideoContribution",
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
    "subtitle_unsupported_targets",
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


@dataclass(frozen=True, slots=True)
class ElementAudioContribution:
    key: ElementContributionKey
    timeline_range: TimeRange
    source_range: TimeRange
    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None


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
    for clip in resolved.timeline.clips:
        if clip.timeline_range.overlaps(scope):
            points.add(clip.timeline_range.start)
            points.add(clip.timeline_range.end)
        for element in clip.elements:
            absolute = absolute_element_range(clip, element)
            if absolute.overlaps(scope):
                points.add(absolute.start)
                points.add(absolute.end)
    return tuple(
        sorted(point for point in points if scope.start <= point <= scope.end)
    )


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
                layers.append(
                    VisibleVideoLayer(
                        key=_key(track, item, element),
                        order=(track_index, element_index),
                        absolute_range=absolute,
                        anchor_time=at,
                        source_start=(
                            element.source_range.start + (at - absolute.start)
                        ),
                        conform=element.conform,
                        transform=compositing.transform,
                        opacity=compositing.opacity,
                        blend_mode=compositing.blend_mode,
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
    return ElementVideoContribution(
        key=selection.key,
        timeline_range=timeline_range,
        source_range=TimeRange(
            start=(
                selection.source_start
                + (timeline_range.start - selection.anchor_time)
            ),
            duration=timeline_range.duration,
        ),
        conform=selection.conform,
        transform=selection.transform,
        opacity=selection.opacity,
        blend_mode=selection.blend_mode,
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
                        timeline_range=timeline_range,
                        source_range=TimeRange(
                            start=(
                                element.source_range.start
                                + (timeline_range.start - absolute.start)
                            ),
                            duration=timeline_range.duration,
                        ),
                    )
                )
    return tuple(contributions)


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
        )
    assert isinstance(right, ElementAudioContribution)
    if left.level_db != right.level_db or left.channels != right.channels:
        return None
    return ElementAudioContribution(
        key=left.key,
        timeline_range=merged_range,
        source_range=merged_source,
        level_db=left.level_db,
        channels=left.channels,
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


def subtitle_unsupported_targets(
    project: Project,
) -> tuple[tuple[str, str, str], ...]:
    """Every Subtitle Element, as ``(track_id, clip_id, element_id)``.

    Any hit keeps the Program result ``unsupported`` (the existing
    ``ProgramUnsupportedCode.TEXT_CLIP`` boundary): Preview/Export must block
    instead of playing or exporting successfully with subtitles silently
    dropped.
    """

    resolved = _require_project(project)
    targets: list[tuple[str, str, str]] = []
    for track in resolved.timeline.tracks:
        for item in track.items:
            for element in item.elements:
                if isinstance(element, SubtitleElement):
                    targets.append((track.id, item.id, element.id))
    return tuple(targets)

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
