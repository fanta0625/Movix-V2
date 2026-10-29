"""Animation sticker command payloads and controlled resource construction.

Owner: ``movix.app``. This module mints identities and builds the one
``ProjectEditRequest`` for the animation sticker increment:

* one explicit import of an already validated ``movix.media`` animation probe as
  a persistent Core ``AnimationResource`` (one transaction, no second writer);
* one explicit removal of an unreferenced resource;
* the documented default ``AnimationStickerObject`` a card Add creates at the
  current playhead.

The physical probe, SHA-256 content identity and unsupported-feature rejection
stay in ``movix.media``; this module only chooses identity, name and defaults.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from uuid import uuid4

from movix.core import (
    AnimationPlayback,
    AnimationResource,
    AnimationStickerObject,
    EntityId,
    GraphicsFade,
    LocalSemanticMediaTarget,
    Time,
    TimeRange,
)
from movix.editing import (
    ImportAnimationResourceEdit,
    ProjectEditOperation,
    ProjectEditRequest,
    ProjectEditVersion,
    RemoveAnimationResourceEdit,
)
from movix.media import AnimationDocumentProbe

__all__ = (
    "ImportAnimationResourceCommandPayload",
    "RemoveAnimationResourceCommandPayload",
    "animation_default_sticker",
    "animation_resource_id",
    "build_animation_request",
    "create_animation_resource",
)

DEFAULT_ANIMATION_STICKER_DURATION_SECONDS = 5


def animation_resource_id() -> EntityId:
    """Mint one stable animation resource identity."""

    return f"animation-{uuid4().hex}"


def create_animation_resource(
    *,
    probe: AnimationDocumentProbe,
    semantic_media_target: LocalSemanticMediaTarget,
    name: str,
) -> AnimationResource:
    """Build the persistent resource for one validated probe."""

    if not isinstance(probe, AnimationDocumentProbe):
        raise TypeError("probe must be an AnimationDocumentProbe")
    if not isinstance(semantic_media_target, LocalSemanticMediaTarget):
        raise TypeError("semantic_media_target must be a local media target")
    return AnimationResource(
        animation_resource_id(),
        name,
        semantic_media_target,
        probe.content_sha256,
        probe.width,
        probe.height,
        probe.frame_count,
        probe.frame_rate,
        probe.format,
    )


def animation_default_sticker(
    resource: AnimationResource,
    *,
    start: Time = Time.zero(),
    duration: Time | None = None,
) -> AnimationStickerObject:
    """Return the documented default sticker for one imported resource.

    Placement is normalized to the display raster: top-left at ``(1/10, 1/10)``
    with a quarter-width footprint, full opacity, no Fade and 1x looping
    playback from the resource's first frame.
    """

    if not isinstance(resource, AnimationResource):
        raise TypeError("resource must be an AnimationResource")
    if not isinstance(start, Time):
        raise TypeError("start must be a Time")
    resolved_duration = (
        Time.seconds(DEFAULT_ANIMATION_STICKER_DURATION_SECONDS)
        if duration is None
        else duration
    )
    return AnimationStickerObject(
        f"graphics-{uuid4().hex}",
        TimeRange(start, resolved_duration),
        GraphicsFade(),
        resource.id,
        AnimationPlayback(),
        Fraction(1, 10),
        Fraction(1, 10),
        Fraction(1, 4),
        Fraction(1),
    )


@dataclass(frozen=True, slots=True)
class ImportAnimationResourceCommandPayload:
    """Publish one already validated animation resource."""

    resource: AnimationResource

    def __post_init__(self) -> None:
        if not isinstance(self.resource, AnimationResource):
            raise TypeError("resource must be an AnimationResource")


@dataclass(frozen=True, slots=True)
class RemoveAnimationResourceCommandPayload:
    """Remove one unreferenced animation resource."""

    resource_id: EntityId

    def __post_init__(self) -> None:
        if not isinstance(self.resource_id, str) or not self.resource_id:
            raise ValueError("resource_id must be a non-empty EntityId")


def _request(
    version: ProjectEditVersion,
    operation: ProjectEditOperation,
    name: str,
    impact: str,
) -> ProjectEditRequest:
    return ProjectEditRequest(
        expected=version,
        operations=(operation,),
        name=name,
        impact_summary=(impact,),
    )


def build_animation_request(
    version: ProjectEditVersion,
    payload: object,
) -> ProjectEditRequest | str:
    """Build the one edit request for one animation resource intent."""

    if isinstance(payload, ImportAnimationResourceCommandPayload):
        return _request(
            version,
            ImportAnimationResourceEdit(payload.resource),
            "Import animation resource",
            payload.resource.id,
        )
    if isinstance(payload, RemoveAnimationResourceCommandPayload):
        return _request(
            version,
            RemoveAnimationResourceEdit(payload.resource_id),
            "Remove animation resource",
            payload.resource_id,
        )
    return "animation_payload_invalid"
