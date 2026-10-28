"""Element algebra for composite Clip edits (``OPEN-087``).

Owner: ``movix.core``. This module owns the pure, project-independent part of
Trim / Split / Slip on a composite :class:`~movix.core._clip.Clip`:
how each Element's local ``clip_range`` and stream-local ``source_range`` are
recomputed, which Elements survive, and how identity is assigned on Split.

It implements the rules owned by [Sequence / Program Model §15.6] and does not
touch Tracks, Track order, neighbours, frame alignment or Stream binding:
``TimelineEditor`` publishes the results and
``validate_clip_media_bindings`` enforces edit-rate/source bounds, so this
module cannot disagree with the reader.

Anchor rule (the reason this module exists): in the composite model
``source_range.start`` is anchored to the Element's **own** start, i.e. to
program time ``container.start + clip_range.start``. Moving the container origin
therefore changes ``clip_range`` but leaves ``source_range.start`` alone, while
truncating a side changes both the ``clip_range`` and the ``source_range``
duration by the same amount. Every branch below goes through
:func:`_resized`, which applies the owning Clip's ``time_map`` so the source
window duration always follows the program window, and the two can never drift.

Element order is always preserved and Split keeps the original Element ID on the
left while the right side of a crossing Element takes a caller-supplied ID.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from ._animation import ClipAnimation, copy_animation_for_new_clip
from ._audio_mix import ClipAudioFade
from ._clip import (
    AudioElement,
    Clip,
    ClipColorAdjustments,
    ClipCompositing,
    ClipEffect,
    ClipElement,
    VideoElement,
)
from ._effects import _copy_effects_for_new_clip
from ._lut import ClipCreativeLut
from ._time_map import ClipFreeze, ClipTimeMap
from ._types import EntityId
from ._validation import validate_entity_id
from .errors import CoreError, ErrorCode
from .time import Time, TimeRange

__all__ = (
    "copy_clip",
    "ripple_head_trim",
    "slip_clip",
    "split_clip",
    "split_clip_residues",
    "trim_clip_end",
    "trim_clip_start",
)

_ZERO = Time.zero()


def _require_time(value: object, *, field_name: str, clip_id: EntityId) -> Time:
    if not isinstance(value, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            f"{field_name} must be a Time",
            entity_id=clip_id,
            details={field_name: repr(value)},
        )
    return value


def _source_duration(
    time_map: ClipTimeMap | None,
    program_duration: Time,
    *,
    tail: Time = Time.zero(),
) -> Time:
    """Program duration -> retained source window duration.

    ``tail`` is the unplayed material an Element keeps for the current speed; it
    rides along with the window so a split, trim or extend never silently
    throws away the remainder that makes a later 1x switch exact.
    """

    if time_map is None:
        return program_duration + tail
    if isinstance(time_map, ClipFreeze):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "A freeze Clip does not derive its source window from program time",
        )
    return Time.seconds(
        program_duration.to_fraction() * time_map.speed
    ) + tail


def _retained_tail(
    element: ClipElement,
    time_map: ClipTimeMap | None,
) -> Time:
    """Unplayed source material this Element keeps at the current speed."""

    if time_map is None or isinstance(time_map, ClipFreeze):
        return Time.zero()
    played = Time.seconds(
        element.clip_range.duration.to_fraction() * time_map.speed
    )
    tail = element.source_range.duration - played
    return tail if tail > Time.zero() else Time.zero()


def _resized(
    element: ClipElement,
    *,
    time_map: ClipTimeMap | None = None,
    clip_range: TimeRange,
    source_start: Time | None = None,
    source_shift: Time | None = None,
    keep_tail: bool = True,
) -> ClipElement:
    """Return a copy with a new ``clip_range`` and a consistent source window.

    The source window start is kept unless ``source_start`` or ``source_shift``
    says otherwise (``source_shift`` is expressed in *source* time; the head and
    split callers convert their program delta first). The source window duration
    follows the owning Clip's time map plus the Element's retained tail, and a
    freeze Clip keeps its single held frame whatever the program window becomes.

    ``keep_tail=False`` is for a truncation that moves the Element's end away
    from the container end (the left side of a split): the source window must
    stop at the cut instead of carrying material that belongs to the other side.
    """

    if source_start is not None and source_shift is not None:
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "Provide either source_start or source_shift, not both",
            entity_id=element.id,
        )
    if isinstance(time_map, ClipFreeze):
        return replace(element, clip_range=clip_range)
    start = element.source_range.start
    if source_start is not None:
        start = source_start
    elif source_shift is not None:
        start = start + source_shift
    tail = _retained_tail(element, time_map) if keep_tail else Time.zero()
    return replace(
        element,
        clip_range=clip_range,
        source_range=TimeRange(
            start=start,
            duration=_source_duration(
                time_map, clip_range.duration, tail=tail
            ),
        ),
    )


def _reselect_primary(
    elements: Sequence[ClipElement],
    original_primary_id: EntityId,
) -> EntityId:
    """Keep the original primary when it survived, else take the first."""

    for element in elements:
        if element.id == original_primary_id:
            return original_primary_id
    return elements[0].id


def _retained_effects(
    clip: Clip, elements: Sequence[ClipElement]
) -> tuple[ClipEffect, ...]:
    """Return the effects a rebuilt result must carry (Contract section 3.4).

    A result that keeps at least one video element copies the source Clip's
    ordered stack value for value; a result with no video element must carry an
    empty stack so no orphan entry survives a detach-derived removal.
    """

    if any(isinstance(element, VideoElement) for element in elements):
        return clip.effects
    return ()


def _retained_compositing(
    clip: Clip, elements: Sequence[ClipElement]
) -> ClipCompositing | None:
    """Return the compositing a rebuilt result must carry (Contract §3.4).

    A result that keeps at least one video element copies the source Clip's
    compositing value; a result with no video element must carry ``None`` so no
    orphan field survives a detach/overwrite-derived removal.
    """

    if any(isinstance(element, VideoElement) for element in elements):
        return clip.compositing
    return None


def _retained_color(
    clip: Clip, elements: Sequence[ClipElement]
) -> ClipColorAdjustments | None:
    """Return the static grading a rebuilt result must carry.

    Grading is Clip-owned static content: move, trim, slip, ripple, roll and
    split keep the exact value on every result that still has a video element.
    A result with no video element carries None so no orphan grading survives a
    detach/overwrite-derived removal (Color Contract section 3).
    """

    if any(isinstance(element, VideoElement) for element in elements):
        return clip.color
    return None


def _retained_lut(
    clip: Clip, elements: Sequence[ClipElement]
) -> ClipCreativeLut | None:
    """Return the creative LUT reference a rebuilt result must carry.

    A creative LUT is a Program colour operation on decoded video, so move,
    trim, slip, ripple, roll and split keep the exact reference on every result
    that still has a video element. A result with no video element carries None
    so no orphan LUT reference survives a detach/overwrite-derived removal.
    """

    if any(isinstance(element, VideoElement) for element in elements):
        return clip.lut
    return None


def _copy_compositing_for_result(
    compositing: ClipCompositing | None,
    *,
    clip_id: EntityId,
    time_shift: Time,
) -> ClipCompositing | None:
    """Copy a Clip's compositing onto a rebuilt result Clip.

    A result with no video element carries ``None``. When the result is a new
    Clip, its keyframes get independent identities and their local times are
    rebased by ``time_shift`` so a split / residue reproduces the pre-edit
    per-frame result while remaining separately editable (``FXK-REQ-110``).
    """

    if compositing is None:
        return None
    if compositing.animation is None:
        return compositing
    return replace(
        compositing,
        animation=copy_animation_for_new_clip(
            compositing.animation,
            clip_id=clip_id,
            time_shift=time_shift,
        ),
    )

    if any(isinstance(element, VideoElement) for element in elements):
        return clip.compositing
    return None


def _retained_audio_fade(
    clip: Clip, elements: Sequence[ClipElement]
) -> ClipAudioFade | None:
    """Retain the Clip-owned audio fade only while an audio member remains."""

    if any(isinstance(element, AudioElement) for element in elements):
        return clip.audio_fade
    return None


def _rebuild(
    clip: Clip,
    *,
    timeline_range: TimeRange,
    elements,
    clip_id: EntityId | None = None,
    effects: Sequence[ClipEffect] | None = None,
    local_time_shift: Time | None = None,
) -> Clip:
    element_values = tuple(elements)
    if not element_values:  # pragma: no cover - guarded by callers
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Edit would leave the Clip without elements",
            entity_id=clip.id,
            path="elements",
        )
    resolved_clip_id = clip.id if clip_id is None else clip_id
    if effects is None:
        effects = _retained_effects(clip, element_values)
        if resolved_clip_id != clip.id:
            effects = _copy_effects_for_new_clip(effects, resolved_clip_id)
    if local_time_shift is not None:
        effects = tuple(
            replace(effect, active_range=TimeRange(
                effect.active_range.start - local_time_shift,
                effect.active_range.duration,
            )) if effect.active_range is not None else effect
            for effect in effects
        )
    compositing = _retained_compositing(clip, element_values)
    if compositing is not None and resolved_clip_id != clip.id:
        compositing = _copy_compositing_for_result(
            compositing,
            clip_id=resolved_clip_id,
            time_shift=(
                Time.zero() if local_time_shift is None else local_time_shift
            ),
        )
    return Clip(
        id=resolved_clip_id,
        name=clip.name,
        timeline_range=timeline_range,
        elements=element_values,
        primary_element_id=_reselect_primary(
            element_values, clip.primary_element_id
        ),
        metadata=clip.metadata,
        compositing=compositing,
        effects=effects,
        color=_retained_color(clip, element_values),
        lut=_retained_lut(clip, element_values),
        audio_fade=_retained_audio_fade(clip, element_values),
        time_map=clip.time_map,
    )


def trim_clip_start(clip: Clip, new_start: Time) -> Clip:
    """Trim the Clip start to ``new_start``, keeping Element mappings exact.

    ``delta = old start - new_start`` is positive when trimming outward. Only
    Elements whose ``clip_range.start`` was ``0`` follow the moved origin and
    consume source handle; every other Element keeps both its absolute program
    position and its source anchor. An Element that no longer intersects the
    container is dropped, and the result is rejected when none survive.
    """

    if not isinstance(clip, Clip):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "trim_clip_start requires a Clip",
            details={"clip_type": type(clip).__name__},
        )
    new_start = _require_time(new_start, field_name="new_start", clip_id=clip.id)
    if new_start < _ZERO:
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "trim_clip_start new_start must not be negative",
            entity_id=clip.id,
            details={"new_start": repr(new_start)},
        )
    old_range = clip.timeline_range
    if new_start >= old_range.end:
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "trim_clip_start must remain before the Clip end",
            entity_id=clip.id,
        )
    if new_start == old_range.start:
        return clip
    if clip.is_freeze:
        duration = old_range.end - new_start
        return _rebuild(
            clip,
            timeline_range=TimeRange(new_start, duration),
            elements=(
                replace(
                    clip.elements[0],
                    clip_range=TimeRange(_ZERO, duration),
                ),
            ),
        )

    kept, _ = _recompute_head(clip, head_shift=old_range.start - new_start)
    return _rebuild(
        clip,
        timeline_range=TimeRange(new_start, old_range.end - new_start),
        elements=kept,
        local_time_shift=new_start - old_range.start,
    )


def ripple_head_trim(clip: Clip, delta: Time) -> Clip:
    """Ripple head trim: rebase the content head without moving the container.

    ``delta`` is the in-point edit measured against the Clip's current start, so
    ``delta > 0`` advances the in-point (the Clip gets shorter) and ``delta < 0``
    restores it (the Clip gets longer). Unlike :func:`trim_clip_start`, the
    resulting container **start never moves** — it stays flush with its
    predecessor, which is what makes restoring an in-point at Timeline zero
    possible. The element truncation/extension algebra is the shared one, so
    frame alignment and source bounds are still enforced by the caller.
    """

    if not isinstance(clip, Clip):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "ripple_head_trim requires a Clip",
            details={"clip_type": type(clip).__name__},
        )
    delta = _require_time(delta, field_name="delta", clip_id=clip.id)
    if delta == _ZERO:
        return clip
    old_range = clip.timeline_range
    if clip.is_freeze:
        duration = old_range.duration - delta
        return _rebuild(
            clip,
            timeline_range=TimeRange(old_range.start, duration),
            elements=(
                replace(
                    clip.elements[0],
                    clip_range=TimeRange(_ZERO, duration),
                ),
            ),
            local_time_shift=delta,
        )
    kept, duration = _recompute_head(clip, head_shift=_ZERO - delta)
    return _rebuild(
        clip,
        timeline_range=TimeRange(old_range.start, duration),
        elements=kept,
        local_time_shift=delta,
    )


def _recompute_head(
    clip: Clip,
    *,
    head_shift: Time,
) -> tuple[tuple[ClipElement, ...], Time]:
    """Shared head algorithm: returns the surviving elements and new duration.

    ``head_shift = virtual_new_start_offset`` expressed as
    ``old_container_start - virtual_new_start`` (positive when the head would
    move outward). The caller decides where the container ends up, which is the
    only difference between a plain Trim start and a Ripple head trim.
    """

    delta = head_shift
    old_range = clip.timeline_range
    time_map = clip.time_map
    kept: list[ClipElement] = []
    for element in clip.elements:
        start = element.clip_range.start
        if delta > _ZERO and start == _ZERO:
            # Flush with the moved origin: follow it and extend into handle.
            # The handle is consumed in *source* time, i.e. scaled by the speed.
            kept.append(
                _resized(
                    element,
                    time_map=time_map,
                    clip_range=TimeRange(
                        _ZERO,
                        element.clip_range.duration + delta,
                    ),
                    source_shift=Time.zero() - clip.source_offset_at(delta),
                )
            )
            continue
        retained_end = element.clip_range.end + delta
        if retained_end <= _ZERO:
            continue
        offset = start + delta
        if offset >= _ZERO:
            # Interior or shifted element: keep its absolute program position
            # and its source anchor; only the local offset changes.
            kept.append(
                _resized(
                    element,
                    time_map=time_map,
                    clip_range=TimeRange(offset, retained_end - offset),
                )
            )
            continue
        left_cut = -offset
        kept.append(
            _resized(
                element,
                time_map=time_map,
                clip_range=TimeRange(_ZERO, retained_end),
                source_shift=clip.source_offset_at(left_cut),
            )
        )

    if not kept:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Trim would leave the Clip without elements",
            entity_id=clip.id,
            path="elements",
        )
    return tuple(kept), old_range.duration + delta


def trim_clip_end(clip: Clip, new_end: Time) -> Clip:
    """Trim the Clip end to ``new_end``.

    Only Elements flush with the old container end follow the moved end; an
    Element that no longer intersects the container is dropped, and a partially
    intersecting Element is truncated together with its source window. Interior
    Elements are never extended.
    """

    if not isinstance(clip, Clip):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "trim_clip_end requires a Clip",
            details={"clip_type": type(clip).__name__},
        )
    new_end = _require_time(new_end, field_name="new_end", clip_id=clip.id)
    old_range = clip.timeline_range
    if new_end <= old_range.start:
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "trim_clip_end must remain after the Clip start",
            entity_id=clip.id,
        )
    if new_end == old_range.end:
        return clip

    epsilon = new_end - old_range.end
    old_duration = old_range.duration
    new_duration = new_end - old_range.start
    time_map = clip.time_map
    if clip.is_freeze:
        return _rebuild(
            clip,
            timeline_range=TimeRange(old_range.start, new_duration),
            elements=(
                replace(
                    clip.elements[0],
                    clip_range=TimeRange(_ZERO, new_duration),
                ),
            ),
        )
    kept: list[ClipElement] = []
    for element in clip.elements:
        if epsilon > _ZERO and element.clip_range.end == old_duration:
            kept.append(
                _resized(
                    element,
                    time_map=time_map,
                    clip_range=TimeRange(
                        element.clip_range.start,
                        element.clip_range.duration + epsilon,
                    ),
                )
            )
            continue
        if element.clip_range.start >= new_duration:
            continue
        if element.clip_range.end > new_duration:
            kept.append(
                _resized(
                    element,
                    time_map=time_map,
                    clip_range=TimeRange(
                        element.clip_range.start,
                        new_duration - element.clip_range.start,
                    ),
                )
            )
            continue
        kept.append(element)

    if not kept:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Trim would leave the Clip without elements",
            entity_id=clip.id,
            path="elements",
        )
    return _rebuild(
        clip,
        timeline_range=TimeRange(old_range.start, new_duration),
        elements=kept,
    )


def slip_clip(clip: Clip, delta: Time) -> Clip:
    """Move every media Element's source window by ``delta``.

    Program position, duration, element order, ``clip_range`` and subtitle
    content are unchanged. A zero delta returns the same Clip; the caller bounds
    the resulting source window against the Stream facts.
    """

    if not isinstance(clip, Clip):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "slip_clip requires a Clip",
            details={"clip_type": type(clip).__name__},
        )
    delta = _require_time(delta, field_name="delta", clip_id=clip.id)
    if delta == _ZERO:
        return clip
    elements: list[ClipElement] = []
    for element in clip.elements:
        elements.append(
            replace(
                element,
                source_range=TimeRange(
                    element.source_range.start + delta,
                    element.source_range.duration,
                ),
            )
        )
    return Clip(
        id=clip.id,
        name=clip.name,
        timeline_range=clip.timeline_range,
        elements=tuple(elements),
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=clip.effects,
        color=clip.color,
        lut=clip.lut,
        audio_fade=clip.audio_fade,
        time_map=clip.time_map,
    )


def split_clip(
    clip: Clip,
    at: Time,
    *,
    new_clip_id: EntityId,
    new_element_ids: Sequence[EntityId],
) -> tuple[Clip, Clip]:
    """Split ``clip`` at ``at`` into ``(left, right)``.

    The left result keeps the Clip ID, name, start and the original Element IDs;
    the right result takes ``new_clip_id``. A crossing Element keeps its ID on
    the left and takes one of ``new_element_ids`` (consumed in element order) on
    the right. Each side's primary is the original primary when present,
    otherwise that side's first Element.
    """

    if not isinstance(clip, Clip):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "split_clip requires a Clip",
            details={"clip_type": type(clip).__name__},
        )
    at = _require_time(at, field_name="at", clip_id=clip.id)
    resolved_clip_id = validate_entity_id(new_clip_id)
    if resolved_clip_id == clip.id:
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "Split right result must not reuse the source Clip ID",
            entity_id=clip.id,
        )
    if not clip.timeline_range.contains_strict(at):
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "Split point must be strictly inside the Clip range",
            entity_id=clip.id,
            details={"at": repr(at)},
        )
    try:
        new_ids = tuple(validate_entity_id(value) for value in new_element_ids)
    except TypeError as error:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "new_element_ids must be a sequence of Entity IDs",
        ) from error
    if len(set(new_ids)) != len(new_ids):
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "new_element_ids must be unique",
            details={"new_element_ids": sorted(new_ids)},
        )
    if any(
        new_id in {element.id for element in clip.elements} for new_id in new_ids
    ):
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "new_element_ids must not reuse an existing Element ID",
            entity_id=clip.id,
        )

    left_offset = at - clip.timeline_range.start
    right_duration = clip.timeline_range.end - at
    left_elements: list[ClipElement] = []
    right_elements: list[ClipElement] = []
    new_id_cursor = 0
    for element in clip.elements:
        start = element.clip_range.start
        end = element.clip_range.end
        if end <= left_offset:
            left_elements.append(element)
            continue
        if start >= left_offset:
            right_elements.append(
                _resized(
                    element,
                    time_map=clip.time_map,
                    clip_range=TimeRange(start - left_offset, end - start),
                )
            )
            continue
        # Crossing element: left keeps the ID and the source anchor, right
        # continues the source from the split point with a new ID.
        if new_id_cursor >= len(new_ids):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Split crossing elements require one new Element ID each",
                entity_id=clip.id,
                details={"required": new_id_cursor + 1, "provided": len(new_ids)},
            )
        left_duration = left_offset - start
        right_element_id = new_ids[new_id_cursor]
        new_id_cursor += 1
        left_elements.append(
            _resized(
                element,
                time_map=clip.time_map,
                clip_range=TimeRange(start, left_duration),
                keep_tail=False,
            )
        )
        right_element = _resized(
            element,
            time_map=clip.time_map,
            clip_range=TimeRange(_ZERO, end - left_offset),
            source_shift=clip.source_offset_at(left_duration),
        )
        right_elements.append(replace(right_element, id=right_element_id))

    if new_id_cursor != len(new_ids):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "new_element_ids must match the number of crossing elements",
            entity_id=clip.id,
            details={"expected": new_id_cursor, "provided": len(new_ids)},
        )
    if not left_elements or not right_elements:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Split must leave elements on both sides",
            entity_id=clip.id,
        )

    left = _rebuild(
        clip,
        timeline_range=TimeRange(clip.timeline_range.start, left_offset),
        elements=left_elements,
    )
    right = _rebuild(
        clip,
        timeline_range=TimeRange(at, right_duration),
        elements=right_elements,
        clip_id=resolved_clip_id,
        effects=(
            _copy_effects_for_new_clip(clip.effects, resolved_clip_id)
            if any(
                isinstance(element, VideoElement)
                for element in right_elements
            )
            else ()
        ),
        local_time_shift=left_offset,
    )
    return left, right


def split_clip_residues(
    clip: Clip,
    *,
    left_end: Time,
    right_start: Time,
    new_clip_id: EntityId,
    new_element_ids: Sequence[EntityId] = (),
) -> tuple[Clip | None, Clip | None]:
    """Construct the kept left/right residues of an Overwrite cut.

    The removed region is ``[left_end, right_start)`` in Timeline coordinates,
    with ``clip.start < left_end <= right_start < clip.end``. The left residue
    keeps the original Clip ID; the right residue takes ``new_clip_id``. Either
    side is ``None`` when no Element survives there, so no empty intermediate
    Clip is ever built and the Clip non-empty invariant is untouched.

    Element identity is assigned by the actual retained results:

    * an Element that survives on only one side (including a truncated
      Element) keeps its ID;
    * an Element that crosses **both** cuts survives on both sides: the left
      keeps the ID and the right consumes one ``new_element_ids`` entry.

    ``new_element_ids`` must therefore match exactly the number of Elements
    crossing both cuts. An Element entirely inside the removed region is
    dropped and consumes nothing.
    """

    if not isinstance(clip, Clip):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "split_clip_residues requires a Clip",
            details={"clip_type": type(clip).__name__},
        )
    resolved_left = _require_time(left_end, field_name="left_end", clip_id=clip.id)
    resolved_right = _require_time(
        right_start, field_name="right_start", clip_id=clip.id
    )
    resolved_clip_id = validate_entity_id(new_clip_id)
    if resolved_clip_id == clip.id:
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "Residue right side must not reuse the source Clip ID",
            entity_id=clip.id,
        )
    old_range = clip.timeline_range
    if not (
        old_range.start < resolved_left
        and resolved_left <= resolved_right
        and resolved_right < old_range.end
    ):
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "Residue cuts must be strictly inside the Clip range",
            entity_id=clip.id,
            details={
                "left_end": repr(resolved_left),
                "right_start": repr(resolved_right),
            },
        )
    try:
        new_ids = tuple(validate_entity_id(value) for value in new_element_ids)
    except TypeError as error:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "new_element_ids must be a sequence of Entity IDs",
        ) from error
    if len(set(new_ids)) != len(new_ids):
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "new_element_ids must be unique",
            details={"new_element_ids": sorted(new_ids)},
        )
    existing_ids = {element.id for element in clip.elements}
    if any(new_id in existing_ids for new_id in new_ids):
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "new_element_ids must not reuse an existing Element ID",
            entity_id=clip.id,
        )

    left_local = resolved_left - old_range.start
    right_local = resolved_right - old_range.start
    new_id_cursor = 0
    left_elements: list[ClipElement] = []
    right_elements: list[ClipElement] = []
    for element in clip.elements:
        start = element.clip_range.start
        end = element.clip_range.end
        in_left = start < left_local
        in_right = end > right_local
        if in_left:
            if end <= left_local:
                left_elements.append(element)
            else:
                left_elements.append(
                    _resized(
                        element,
                        time_map=clip.time_map,
                        clip_range=TimeRange(start, left_local - start),
                        keep_tail=False,
                    )
                )
        if not in_right:
            continue
        if start >= right_local:
            # Entirely on the right: keep the Element and its ID.
            right_elements.append(
                _resized(
                    element,
                    time_map=clip.time_map,
                    clip_range=TimeRange(start - right_local, end - start),
                )
            )
            continue
        # Truncated on the left; the source window advances with the cut.
        right_element = _resized(
            element,
            time_map=clip.time_map,
            clip_range=TimeRange(_ZERO, end - right_local),
            source_shift=clip.source_offset_at(right_local - start),
        )
        if in_left:
            # The Element also survives on the left, which keeps the ID.
            if new_id_cursor >= len(new_ids):
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Residue crossing elements require one new Element ID each",
                    entity_id=clip.id,
                    details={
                        "required": new_id_cursor + 1,
                        "provided": len(new_ids),
                    },
                )
            right_element = replace(right_element, id=new_ids[new_id_cursor])
            new_id_cursor += 1
        right_elements.append(right_element)

    if new_id_cursor != len(new_ids):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "new_element_ids must match the number of elements crossing both cuts",
            entity_id=clip.id,
            details={"expected": new_id_cursor, "provided": len(new_ids)},
        )

    left = None
    if left_elements:
        left = _rebuild(
            clip,
            timeline_range=TimeRange(old_range.start, left_local),
            elements=left_elements,
        )
    right = None
    if right_elements:
        right = _rebuild(
            clip,
            timeline_range=TimeRange(
                resolved_right, old_range.duration - right_local
            ),
            elements=right_elements,
            clip_id=resolved_clip_id,
            local_time_shift=right_local,
        )
    return left, right


def copy_clip(
    clip: Clip,
    *,
    new_clip_id: EntityId,
    new_element_ids: Sequence[EntityId],
    start: Time,
) -> Clip:
    """Copy a whole Clip onto a new identity at ``start`` (copy / paste).

    The copy is a complete content snapshot of the composite Clip:

    * every Element is copied in its stable order with a caller-supplied new
      ID, keeping its exact ``clip_range`` and ``source_range`` (including
      internal gaps and hidden extents), its ``conform`` policy, and the Audio
      Element's ``muted`` state and mix;
    * the primary Element keeps its position in the order (the copy's primary
      names the copied Element the source primary maps to, never a positional
      or type guess);
    * Clip-owned compositing / opacity / blend mode / color / name / metadata
      are copied value for value;
    * the effect stack is copied in order with independent entry identities and
      the Clip-local keyframes are copied with independent keyframe identities
      at unchanged local times, so hidden points stay hidden and a later edit
      of either Clip never aliases the other (``FXK-REQ-110``).

    Identity is supplied by the caller (the app identity owner) exactly like
    Split/Detach; this Core primitive never invents an ID. The new Clip and
    Element IDs must be new, otherwise the copy would alias the source Clip.
    """

    if not isinstance(clip, Clip):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "copy_clip requires a Clip",
            details={"clip_type": type(clip).__name__},
        )
    resolved_clip_id = validate_entity_id(new_clip_id)
    if resolved_clip_id == clip.id:
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "Copied Clip must not reuse the source Clip ID",
            entity_id=clip.id,
        )
    try:
        resolved_element_ids = tuple(
            validate_entity_id(value) for value in new_element_ids
        )
    except TypeError as error:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "new_element_ids must be a sequence of Entity IDs",
        ) from error
    if len(resolved_element_ids) != len(clip.elements):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "new_element_ids must cover every source Element exactly once",
            entity_id=clip.id,
            details={
                "expected": len(clip.elements),
                "provided": len(resolved_element_ids),
            },
        )
    if len(set(resolved_element_ids)) != len(resolved_element_ids):
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "new_element_ids must be unique",
            details={"new_element_ids": sorted(resolved_element_ids)},
        )
    source_ids = {element.id for element in clip.elements}
    if any(
        element_id in source_ids or element_id == clip.id
        for element_id in resolved_element_ids
    ):
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            "new_element_ids must not reuse a source Clip or Element ID",
            entity_id=clip.id,
        )
    resolved_start = _require_time(start, field_name="start", clip_id=clip.id)
    if resolved_start < _ZERO:
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "copy_clip start must not be negative",
            entity_id=clip.id,
            details={"start": repr(resolved_start)},
        )

    elements: list[ClipElement] = []
    primary_element_id = resolved_element_ids[0]
    for element, element_id in zip(clip.elements, resolved_element_ids):
        elements.append(replace(element, id=element_id))
        if element.id == clip.primary_element_id:
            primary_element_id = element_id
    compositing = _retained_compositing(clip, elements)
    if compositing is not None:
        compositing = _copy_compositing_for_result(
            compositing,
            clip_id=resolved_clip_id,
            time_shift=_ZERO,
        )
    effects = _retained_effects(clip, elements)
    if effects:
        effects = _copy_effects_for_new_clip(effects, resolved_clip_id)
    return Clip(
        id=resolved_clip_id,
        name=clip.name,
        timeline_range=TimeRange(
            start=resolved_start,
            duration=clip.timeline_range.duration,
        ),
        elements=tuple(elements),
        primary_element_id=primary_element_id,
        metadata=clip.metadata,
        compositing=compositing,
        effects=effects,
        color=_retained_color(clip, elements),
        lut=_retained_lut(clip, elements),
        audio_fade=_retained_audio_fade(clip, elements),
        time_map=clip.time_map,
    )
