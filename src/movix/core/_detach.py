"""Composite ``Clip`` element detach (``OPEN-087``).

Owner: ``movix.core``. This module implements the deterministic domain part of
"分离 / Detach": splitting one composite :class:`~movix.core._clip.Clip`
into a remaining container plus one Clip per detached element, without changing
any timing, source mapping, text, ``conform``, ``muted`` or ordering.

It deliberately does **not** decide new Tracks, insertion order, control state
inheritance or history: those belong to
[Workspace Lifecycle §29.5] (placement plan) and
[Unified History §18] (single transaction). Core only guarantees that the
detached results are fully independent — no group, link, track binding or
back-reference is created — and that identity follows the product rules of
``TE-REQ-147`` / ``TE-REQ-148``:

* partial detach: the remaining container keeps the original Clip ID and name;
  the detached element keeps its own Element ID and gets a new Clip ID;
* detach all: every element becomes a single-element Clip; the result whose
  element was the original ``primary`` inherits the original Clip ID, the rest
  get new Clip IDs; the original Clip ID follows the remaining entity first and
  only falls to the original primary result when nothing remains.

Element IDs are never regenerated: they are the stable identity used by the
menu payload, filmstrip/waveform sampling and detach results.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from ._animation import copy_animation_for_new_clip
from ._clip import (
    AudioElement,
    Clip,
    ClipCompositing,
    ClipElement,
    VideoElement,
)
from ._effects import _copy_effects_for_new_clip
from ._types import EntityId
from ._validation import validate_entity_id
from .errors import CoreError, ErrorCode

__all__ = (
    "DetachResult",
    "OriginalIdOwner",
    "detach_clip_elements",
)

OriginalIdOwner = Literal["remaining", "detached"]


@dataclass(frozen=True, slots=True)
class DetachResult:
    """Outcome of one detach: the remaining container and the detached Clips.

    ``detached`` is always in the original ``elements`` order. ``remaining`` is
    ``None`` only for a full detach. ``original_id_owner`` says which result
    carries the original Clip ID, so history replay and the selection
    projection cannot guess.
    """

    remaining: Clip | None
    detached: tuple[Clip, ...]
    original_id_owner: OriginalIdOwner


def detach_clip_elements(
    clip: Clip,
    element_ids: Sequence[EntityId] | None = None,
    *,
    new_clip_ids: Sequence[EntityId],
) -> DetachResult:
    """Detach the named elements (``None`` = all) from ``clip``.

    ``new_clip_ids`` supplies the Clip IDs for the results that may not reuse
    the original ID, in original element order:

    * partial detach: exactly one new ID per detached element (the remaining
      container keeps the original ID);
    * detach all: exactly ``len(elements) - 1`` new IDs for the results other
      than the original primary's result.

    Every result keeps ``clip.timeline_range`` and its element's exact
    ``clip_range`` / ``source_range`` / text / ``conform`` / ``muted``, and the
    container ``metadata`` is copied verbatim so no container attribute is lost.
    """

    if not isinstance(clip, Clip):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "detach_clip_elements requires a Clip",
            details={"clip_type": type(clip).__name__},
        )

    if element_ids is None:
        selected_ids = [element.id for element in clip.elements]
    else:
        try:
            requested = tuple(element_ids)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "element_ids must be a sequence of Element IDs or None",
            ) from error
        if not requested:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "element_ids must not be empty; pass None to detach all",
                entity_id=clip.id,
            )
        selected_ids = []
        seen: set[EntityId] = set()
        for element_id in requested:
            resolved = validate_entity_id(element_id)
            if resolved in seen:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "element_ids must not repeat an Element ID",
                    entity_id=resolved,
                )
            seen.add(resolved)
            if not clip.has_element(resolved):
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "Clip does not own this Element",
                    entity_id=resolved,
                    path=f"clips.{clip.id}.elements.{resolved}",
                )
            selected_ids.append(resolved)
        # Keep the authoritative element order, not the caller's order.
        selected_ids = [
            element.id
            for element in clip.elements
            if element.id in seen
        ]

    selected = set(selected_ids)
    remaining_elements: list[ClipElement] = [
        element for element in clip.elements if element.id not in selected
    ]
    detached_elements: list[ClipElement] = [
        element for element in clip.elements if element.id in selected
    ]

    try:
        new_ids = tuple(validate_entity_id(value) for value in new_clip_ids)
    except TypeError as error:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "new_clip_ids must be a sequence of Entity IDs",
        ) from error
    if len(set(new_ids)) != len(new_ids):
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "new_clip_ids must be unique",
            details={"new_clip_ids": sorted(new_ids)},
        )
    if clip.id in new_ids:
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "A detach result Clip ID must not reuse the source Clip ID",
            entity_id=clip.id,
        )

    if not remaining_elements:
        expected_new = len(detached_elements) - 1
        if len(new_ids) != expected_new:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Full detach requires one new Clip ID per non-primary result",
                entity_id=clip.id,
                details={
                    "expected": expected_new,
                    "provided": len(new_ids),
                },
            )
        results: list[Clip] = []
        id_cursor = 0
        for element in detached_elements:
            inherits = element.id == clip.primary_element_id
            result_id = clip.id if inherits else new_ids[id_cursor]
            if not inherits:
                id_cursor += 1
            results.append(_single_element_clip(clip, element, result_id))
        _ensure_unique_ids(clip, results)
        return DetachResult(
            remaining=None,
            detached=tuple(results),
            original_id_owner="detached",
        )

    if len(new_ids) != len(detached_elements):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Partial detach requires one new Clip ID per detached element",
            entity_id=clip.id,
            details={
                "expected": len(detached_elements),
                "provided": len(new_ids),
            },
        )

    remaining_primary = (
        clip.primary_element_id
        if any(
            element.id == clip.primary_element_id
            for element in remaining_elements
        )
        else remaining_elements[0].id
    )
    remaining_compositing: ClipCompositing | None = None
    if any(
        isinstance(element, VideoElement) for element in remaining_elements
    ):
        remaining_compositing = clip.compositing
    remaining = Clip(
        id=clip.id,
        name=clip.name,
        timeline_range=clip.timeline_range,
        elements=remaining_elements,
        primary_element_id=remaining_primary,
        metadata=clip.metadata,
        compositing=remaining_compositing,
        color=(
            clip.color
            if any(
                isinstance(element, VideoElement)
                for element in remaining_elements
            )
            else None
        ),
        lut=(
            clip.lut
            if any(
                isinstance(element, VideoElement)
                for element in remaining_elements
            )
            else None
        ),
        effects=(
            clip.effects
            if any(
                isinstance(element, VideoElement)
                for element in remaining_elements
            )
            else ()
        ),
        audio_fade=(
            clip.audio_fade
            if any(
                isinstance(element, AudioElement)
                for element in remaining_elements
            )
            else None
        ),
        time_map=clip.time_map,
    )
    results = [
        _single_element_clip(clip, element, new_id)
        for element, new_id in zip(detached_elements, new_ids)
    ]
    _ensure_unique_ids(clip, results)
    return DetachResult(
        remaining=remaining,
        detached=tuple(results),
        original_id_owner="remaining",
    )


def _single_element_clip(
    clip: Clip,
    element: ClipElement,
    clip_id: EntityId,
) -> Clip:
    # A detached video result copies the source compositing; a detached
    # audio-only/subtitle-only result must not carry an orphan field.
    compositing: ClipCompositing | None = (
        clip.compositing if isinstance(element, VideoElement) else None
    )
    if (
        compositing is not None
        and clip_id != clip.id
        and compositing.animation is not None
    ):
        # A detached result with a new Clip ID must own independent keyframe
        # identities so editing one Clip can never alias the other.
        compositing = replace(
            compositing,
            animation=copy_animation_for_new_clip(
                compositing.animation, clip_id=clip_id
            ),
        )
    return Clip(
        id=clip_id,
        name=clip.name,
        timeline_range=clip.timeline_range,
        elements=(element,),
        primary_element_id=element.id,
        metadata=clip.metadata,
        compositing=compositing,
        color=clip.color if isinstance(element, VideoElement) else None,
        lut=clip.lut if isinstance(element, VideoElement) else None,
        effects=(
            _copy_effects_for_new_clip(clip.effects, clip_id)
            if isinstance(element, VideoElement)
            else ()
        ),
        audio_fade=(
            clip.audio_fade if isinstance(element, AudioElement) else None
        ),
        time_map=clip.time_map,
    )


def _ensure_unique_ids(clip: Clip, results: Sequence[Clip]) -> None:
    seen: set[EntityId] = set()
    for result in results:
        if result.id in seen:
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Detach result Clip IDs must be unique",
                entity_id=result.id,
                details={"source_clip_id": clip.id},
            )
        seen.add(result.id)
