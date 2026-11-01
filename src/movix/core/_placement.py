"""Composite ``Clip`` placement assembly (``OPEN-087``).

Owner: ``movix.core``. This module turns an ordered set of already-resolved
placement components (at most one video, zero or more audio) into the single
composite :class:`~movix.core._clip.Clip` that the user sees as one
card.

Coordinate contract (owned by [Workspace Lifecycle §29.8], implemented through
:mod:`movix.core._source_mapping`):

* ``PlacementComponent.asset_range`` is an **Asset presentation range**, the
  coordinate system of ``SourceRange`` / ``SourceAvailability`` / Source
  Monitor In/Out marks; every stream of the Asset shares it.
* The Clip container is the **union of those presentation ranges**, so it is
  computed in that one coordinate system.
* ``Element.clip_range`` is the component's offset inside that union. A
  difference of two positions in one shared coordinate, so it needs no
  conversion.
* ``Element.source_range`` is **stream-local** and is produced by
  :func:`~movix.core._source_mapping.local_source_range`, i.e.
  ``asset_range.start - stream.presentation_offset`` with the stream duration
  bound. This is the same conversion ``TimelineEditor`` uses, so the composite
  and linked-A/V paths cannot drift.

Consequences: a component whose stream starts later in the Asset keeps its own
local offset, a stream with a non-zero ``presentation_offset`` is not written
into the graph as if the Asset origin were its origin, and no component is
stretched, clipped or snapped.

Identity: each component carries its own ``element_id`` supplied by the caller.
Element identity is the instance identity of this placement and is deliberately
**separate from the media reference** (``asset_id`` / ``stream_id``); one Asset
can be placed many times, and each placement has distinct Clip and Element IDs.
Core validates uniqueness but does not invent IDs: the id allocation owner stays
where it is (``movix.app`` plans allocate; the plan is frozen at press time so
transactions, retries and Undo/Redo replay the same IDs).

This module decides nothing else: tracks, record times, patch resolution and
media admission belong to ``movix.app``; the transaction belongs to
``movix.editing``; stream binding and frame alignment of the assembled result
belong to
:func:`~movix.core._clip.validate_clip_media_bindings` (which the
reader and the editor call too).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ._clip import (
    AudioElement,
    Clip,
    ClipColorAdjustments,
    ClipCompositing,
    ClipElement,
    ClipTransform,
    VideoElement,
)
from ._source_mapping import local_source_range
from ._types import EntityId, Metadata
from ._validation import validate_entity_id
from .enums import ConformPolicy, ElementKind
from .errors import CoreError, ErrorCode
from .time import Time, TimeRange

__all__ = (
    "PlacementComponent",
    "assemble_clip",
)


@dataclass(frozen=True, slots=True)
class PlacementComponent:
    """One resolved placement component.

    ``asset_range`` is the component's **Asset presentation range**: a
    per-stream Source In/Out when the user set one, otherwise the placement
    default range. ``presentation_offset`` and ``stream_duration`` are the facts
    of the referenced stream, used to convert to the stream-local
    ``Element.source_range`` and to bound-check it.

    ``element_id`` is this placement's Element instance identity; it is not
    derived from ``stream_id``.
    """

    element_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    kind: ElementKind
    asset_range: TimeRange
    presentation_offset: Time = Time.zero()
    stream_duration: Time | None = None
    conform: ConformPolicy = ConformPolicy.NONE
    muted: bool = False
    video_transform: ClipTransform | None = None

    def __post_init__(self) -> None:
        validate_entity_id(self.element_id)
        validate_entity_id(self.asset_id)
        validate_entity_id(self.stream_id)
        if not isinstance(self.kind, ElementKind):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Placement component kind must be an ElementKind",
                entity_id=self.element_id,
                details={"kind": repr(self.kind)},
            )
        if not isinstance(self.asset_range, TimeRange):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Placement component asset_range must be a TimeRange",
                entity_id=self.element_id,
            )
        if self.asset_range.start < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Placement component asset_range start must not be negative",
                entity_id=self.element_id,
                details={"start": repr(self.asset_range.start)},
            )
        if not isinstance(self.presentation_offset, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Placement component presentation_offset must be a Time",
                entity_id=self.element_id,
                details={"presentation_offset": repr(self.presentation_offset)},
            )
        if self.presentation_offset < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Placement component presentation_offset must not be negative",
                entity_id=self.element_id,
            )
        if self.stream_duration is not None and (
            not isinstance(self.stream_duration, Time)
            or self.stream_duration <= Time.zero()
        ):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Placement component stream_duration must be a positive Time or None",
                entity_id=self.element_id,
                details={"stream_duration": repr(self.stream_duration)},
            )
        if not isinstance(self.conform, ConformPolicy):
            raise CoreError(
                ErrorCode.UNSUPPORTED_CONFORM,
                "Placement component conform must be a ConformPolicy",
                entity_id=self.element_id,
                details={"conform": repr(self.conform)},
            )
        if not isinstance(self.muted, bool):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Placement component muted must be a boolean",
                entity_id=self.element_id,
                details={"muted": repr(self.muted)},
            )
        if self.kind is ElementKind.VIDEO and self.muted:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Only audio elements carry muted",
                entity_id=self.element_id,
            )
        if self.video_transform is not None:
            if not isinstance(self.video_transform, ClipTransform):
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Placement video_transform must be a ClipTransform or None",
                    entity_id=self.element_id,
                    path="compositing.transform",
                    details={
                        "value_type": type(self.video_transform).__name__,
                    },
                )
            if self.kind is not ElementKind.VIDEO:
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Only a video placement component carries a video_transform",
                    entity_id=self.element_id,
                    path="compositing.transform",
                )


def assemble_clip(
    *,
    clip_id: EntityId,
    name: str,
    at: Time,
    components: Sequence[PlacementComponent],
    primary_element_id: EntityId | None = None,
    metadata: Metadata | None = None,
) -> Clip:
    """Assemble one composite ``Clip`` from resolved placement components.

    ``at`` is the container start on the Timeline. The container duration is the
    union of the components' Asset presentation ranges; every element keeps its
    own ``clip_range`` offset and its own stream-local ``source_range``.
    ``primary_element_id`` (optional) must name exactly one component's
    ``element_id``; otherwise the first component is primary.

    The initial composition of a placement that contains a video component is
    carried by that component's ``video_transform`` ([Effects Contract §3.4]):
    the app placement owner resolves it once from admitted media facts, so a
    placement and its frame-size default stay one edit. ``None`` means the
    identity Transform; this function never derives it from media facts and
    never starts a second transaction.

    Frame/stream validation is intentionally out of scope beyond the source
    bound check: pass the result to
    :func:`~movix.core._clip.validate_clip_media_bindings` with the
    project edit rate and assets. A video element whose offset inside the
    container is not edit-rate aligned is rejected there, never silently snapped
    or dropped.
    """

    if not isinstance(at, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Placement record time must be a Time",
            details={"at": repr(at)},
        )
    if at < Time.zero():
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Placement record time must not be negative",
            details={"at": repr(at)},
        )
    try:
        component_values = tuple(components)
    except TypeError as error:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Placement components must be a sequence",
        ) from error
    if not component_values:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Placement requires at least one video or audio component",
        )
    for index, component in enumerate(component_values):
        if not isinstance(component, PlacementComponent):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Placement components must be PlacementComponent values",
                path=f"components[{index}]",
                details={"value_type": type(component).__name__},
            )

    element_ids = [component.element_id for component in component_values]
    if len(set(element_ids)) != len(element_ids):
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "Placement components must have distinct element_id values",
            details={"element_ids": sorted(element_ids)},
        )

    # Container union in Asset presentation coordinates.
    origin = component_values[0].asset_range.start
    end = component_values[0].asset_range.end
    for component in component_values[1:]:
        if component.asset_range.start < origin:
            origin = component.asset_range.start
        if component.asset_range.end > end:
            end = component.asset_range.end

    elements: list[ClipElement] = []
    for component in component_values:
        local_range = TimeRange(
            start=component.asset_range.start - origin,
            duration=component.asset_range.duration,
        )
        source_range = local_source_range(
            component.asset_range,
            presentation_offset=component.presentation_offset,
            stream_duration=component.stream_duration,
            entity_id=component.element_id,
        )
        if component.kind is ElementKind.VIDEO:
            elements.append(
                VideoElement(
                    id=component.element_id,
                    asset_id=component.asset_id,
                    stream_id=component.stream_id,
                    source_range=source_range,
                    clip_range=local_range,
                    conform=component.conform,
                )
            )
        else:
            elements.append(
                AudioElement(
                    id=component.element_id,
                    asset_id=component.asset_id,
                    stream_id=component.stream_id,
                    source_range=source_range,
                    clip_range=local_range,
                    conform=component.conform,
                    muted=component.muted,
                )
            )

    if primary_element_id is None:
        primary = component_values[0].element_id
    else:
        requested = validate_entity_id(primary_element_id)
        if not any(item.element_id == requested for item in component_values):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "primary_element_id must name one of the placement components",
                entity_id=requested,
                path="primary_element_id",
            )
        primary = requested

    compositing: ClipCompositing | None = None
    video_component = next(
        (
            component
            for component in component_values
            if component.kind is ElementKind.VIDEO
        ),
        None,
    )
    if video_component is not None:
        # Placement/insert/append default (Contract §3.4): the placement-time
        # composition the app resolved for this video component, or the
        # identity Transform when no frame-size default was resolved.
        compositing = ClipCompositing(
            transform=(
                ClipTransform()
                if video_component.video_transform is None
                else video_component.video_transform
            )
        )
    return Clip(
        id=clip_id,
        name=name,
        timeline_range=TimeRange(
            start=at,
            duration=end - origin,
        ),
        elements=elements,
        primary_element_id=primary,
        metadata=metadata,
        compositing=compositing,
        effects=(),
        color=(
            ClipColorAdjustments() if compositing is not None else None
        ),
        lut=None,
        audio_fade=None,
    )
