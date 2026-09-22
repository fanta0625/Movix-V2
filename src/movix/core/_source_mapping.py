"""Asset presentation range <-> stream-local source range mapping.

Owner: ``movix.core``. This module owns the single coordinate conversion used
whenever a caller supplies an **Asset presentation range** (the coordinate
system of ``movix.app.SourceRange`` / ``SourceAvailability`` and of the Source
Monitor In/Out marks) and Core must store the per-stream
``Element.source_range``.

Coordinate systems (the distinction is load bearing):

* **Asset presentation range** - absolute position inside the Asset, shared by
  every stream. A stream is available on
  ``[presentation_offset, presentation_offset + duration)``.
* **Stream-local source range** - 0-based position inside one stream, i.e. the
  only coordinate ``Clip.source_range`` / ``Element.source_range`` ever stores.
  The reverse direction is ``presentation_offset + source_range.start``.
* **Element local ``clip_range``** - offset inside the Clip container. It is a
  difference of two positions in one shared coordinate, so it is identical in
  either system and needs no conversion.

``local_source_range`` is the single implementation of
``asset_range -> stream-local``; ``TimelineEditor._local_source_range`` and the
composite placement assembly both delegate to it so the two paths cannot drift.
"""

from __future__ import annotations

from ._types import EntityId
from .errors import CoreError, ErrorCode
from .time import Time, TimeRange

__all__ = (
    "local_source_range",
    "presentation_range_of",
)


def local_source_range(
    asset_range: TimeRange,
    *,
    presentation_offset: Time,
    stream_duration: Time | None,
    entity_id: EntityId,
    path: str = "asset_source_range",
) -> TimeRange:
    """Convert an Asset presentation range to a stream-local source range.

    Rejects a range that starts before the stream is available
    (``asset_range.start < presentation_offset``) and a range that exceeds a
    known stream duration. Duration is preserved exactly: this conversion never
    clips, stretches or snaps.
    """

    if not isinstance(asset_range, TimeRange):
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "Asset presentation range must be a TimeRange",
            entity_id=entity_id,
            path=path,
        )
    if not isinstance(presentation_offset, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "presentation_offset must be a Time",
            entity_id=entity_id,
            path=path,
            details={"presentation_offset": repr(presentation_offset)},
        )
    if presentation_offset < Time.zero():
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "presentation_offset must not be negative",
            entity_id=entity_id,
            path=path,
            details={"presentation_offset": repr(presentation_offset)},
        )
    if stream_duration is not None and (
        not isinstance(stream_duration, Time) or stream_duration <= Time.zero()
    ):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "stream_duration must be a positive Time or None",
            entity_id=entity_id,
            path=path,
            details={"stream_duration": repr(stream_duration)},
        )

    local_start = asset_range.start - presentation_offset
    if local_start < Time.zero():
        raise CoreError(
            ErrorCode.SOURCE_OUT_OF_BOUNDS,
            "Asset presentation range starts before the Stream is available",
            entity_id=entity_id,
            path=path,
            details={
                "presentation_offset": repr(presentation_offset),
                "asset_range_start": repr(asset_range.start),
            },
        )
    local_range = TimeRange(start=local_start, duration=asset_range.duration)
    if stream_duration is not None and local_range.end > stream_duration:
        raise CoreError(
            ErrorCode.SOURCE_OUT_OF_BOUNDS,
            "Asset presentation range exceeds the Stream duration",
            entity_id=entity_id,
            path=path,
            details={
                "stream_duration": repr(stream_duration),
                "local_range_end": repr(local_range.end),
            },
        )
    return local_range


def presentation_range_of(
    source_range: TimeRange,
    *,
    presentation_offset: Time,
) -> TimeRange:
    """Reverse of :func:`local_source_range`: local range -> presentation range."""

    if not isinstance(source_range, TimeRange):
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "source_range must be a TimeRange",
        )
    if not isinstance(presentation_offset, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "presentation_offset must be a Time",
            details={"presentation_offset": repr(presentation_offset)},
        )
    return TimeRange(
        start=source_range.start + presentation_offset,
        duration=source_range.duration,
    )
