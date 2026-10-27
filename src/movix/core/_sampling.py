"""Element-level Timeline sampling resolution for the composite model.

Owner: ``movix.core``. The filmstrip / waveform consumers resolve a video or
audio **Element's** own source mapping so that one composite Clip is one card
while its Elements keep distinct sample identities. An Element never shares a
sample identity with another Element of the same Clip even when both reference
the same Stream, which is what stops a late detached result from being applied
to the wrong card.

This module owns only the coordinate resolution (which Element covers the
requested program time and what stream-local source time it maps to). Async
scheduling, cache identity, UI scope and late-result acceptance belong to
``movix.media``.
"""

from __future__ import annotations

from dataclasses import dataclass

from ._clip import (
    AudioElement,
    ClipElement,
    VideoElement,
    absolute_element_range,
)
from ._project import Project
from ._types import EntityId
from ._validation import validate_entity_id
from .errors import CoreError, ErrorCode
from .time import Time, TimeRange

__all__ = (
    "ResolvedElementSample",
    "resolve_element_audio_sample",
    "resolve_element_video_sample",
)


@dataclass(frozen=True, slots=True)
class ResolvedElementSample:
    """One Element's resolved program -> stream-local source mapping.

    ``source_time`` is **stream-local**; ``presentation_time`` re-expresses it
    on the Asset presentation timeline so a caller that already has the stream
    facts can feed the existing sample identity without re-deriving the offset.
    """

    timeline_id: EntityId
    track_id: EntityId
    clip_id: EntityId
    element_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    absolute_range: TimeRange
    source_time: Time
    presentation_offset: Time

    @property
    def presentation_time(self) -> Time:
        return self.source_time + self.presentation_offset


def _require_project(project: object) -> Project:
    if not isinstance(project, Project):
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Sampling resolution requires a Project",
            details={"project_type": type(project).__name__},
        )
    return project


def _resolve_element(
    project: object,
    element_id: EntityId,
    at: Time,
    expected: type[ClipElement],
) -> ResolvedElementSample | None:
    resolved_project = _require_project(project)
    resolved_id = validate_entity_id(element_id)
    if not isinstance(at, Time) or at < Time.zero():
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Sampling time must be a non-negative Time",
            entity_id=resolved_id,
            path="at",
            details={"at": repr(at)},
        )
    for track in resolved_project.timeline.tracks:
        for clip in track.items:
            for element in clip.elements:
                if element.id != resolved_id:
                    continue
                if not isinstance(element, expected):
                    raise CoreError(
                        ErrorCode.TRACK_TYPE_MISMATCH,
                        "Element kind does not match the requested sample kind",
                        entity_id=element.id,
                        path=f"timelines.{resolved_project.timeline.id}",
                        details={"element_kind": element.kind.value},
                    )
                absolute = absolute_element_range(clip, element)
                if not absolute.contains(at):
                    return None
                stream = resolved_project.get_asset(
                    element.asset_id
                ).get_stream(element.stream_id)
                return ResolvedElementSample(
                    timeline_id=resolved_project.timeline.id,
                    track_id=track.id,
                    clip_id=clip.id,
                    element_id=element.id,
                    asset_id=element.asset_id,
                    stream_id=element.stream_id,
                    absolute_range=absolute,
                    source_time=(
                        element.source_range.start
                        + clip.source_offset_at(at - absolute.start)
                    ),
                    presentation_offset=stream.presentation_offset,
                )
    raise CoreError(
        ErrorCode.ENTITY_NOT_FOUND,
        "Element was not found on the current Timeline",
        entity_id=resolved_id,
        path=f"timelines.{resolved_project.timeline.id}",
        details={"entity_type": "element"},
    )


def resolve_element_video_sample(
    project: object,
    element_id: EntityId,
    at: Time,
) -> ResolvedElementSample | None:
    """Resolve a video Element at program time ``at``, or ``None`` if uncovered.

    Only the requested Element is resolved (never the visible top-most layer), so
    an occluded Element still samples its own mapping. A time outside the
    Element's absolute half-open range produces no sample; an unknown Element or
    a non-video Element is a structured rejection.
    """

    return _resolve_element(project, element_id, at, VideoElement)


def resolve_element_audio_sample(
    project: object,
    element_id: EntityId,
    at: Time,
) -> ResolvedElementSample | None:
    """Resolve an audio Element at program time ``at``, or ``None`` if uncovered."""

    return _resolve_element(project, element_id, at, AudioElement)
