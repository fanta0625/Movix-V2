"""Source presentation time range model and per-tab session range cache.

Final production consumer: movix.app.SourcePlaybackCoordinator, movix.ui.qt
SourceMonitorPanel (Mark In/Out buttons, range highlight), and future
Source-to-Timeline editing transactions (Append, Insert, Overwrite).
Next wiring gate: Source Monitor Qt consumer adapter/controller wiring and timeline insertion routing.
Deletion condition: Only deleted or replaced if the Source Monitor architecture
and range model is superseded by an accepted ADR/Contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from movix.core import Time, TimeRange


@dataclass(frozen=True, slots=True)
class SourceRange:
    """Immutable source presentation time range for Source Monitor In/Out marks.

    Enforces PM-REQ-042 - PM-REQ-045 and OPEN-031:
    - Uses exact source presentation Time, never float seconds or pixel counts.
    - An active range must be strictly non-empty and satisfy in_time < out_time.
    - Setting In/Out that would cause equality, reversal, or boundary violation
      is strictly rejected.
    - Supports an explicit 'unset' range state (where in_time and out_time are None).
    """

    in_time: Time | None = None
    out_time: Time | None = None
    source_start: Time = Time.zero()
    source_end: Time | None = None
    presentation_offset: Time = Time.zero()

    def __post_init__(self) -> None:
        if not isinstance(self.source_start, Time) or self.source_start < Time.zero():
            raise ValueError("source_start must be a non-negative Time instance")
        if not isinstance(self.presentation_offset, Time) or self.presentation_offset < Time.zero():
            raise ValueError("presentation_offset must be a non-negative Time instance")
        if self.source_end is not None:
            if not isinstance(self.source_end, Time) or self.source_end <= self.source_start:
                raise ValueError("source_end must be a Time strictly greater than source_start")

        if self.in_time is None and self.out_time is None:
            # Explicitly unset range
            return

        if self.in_time is None or self.out_time is None:
            raise ValueError("Both in_time and out_time must be set or both must be None")

        if not isinstance(self.in_time, Time) or not isinstance(self.out_time, Time):
            raise TypeError("in_time and out_time must be Time instances, not float or other types")

        if self.in_time < Time.zero() or self.out_time < Time.zero():
            raise ValueError("in_time and out_time must be non-negative")

        if self.in_time >= self.out_time:
            raise ValueError(
                f"Source range must be non-empty and satisfy in_time < out_time; "
                f"got in_time={self.in_time}, out_time={self.out_time}"
            )

        if self.in_time < self.source_start:
            raise ValueError(
                f"in_time ({self.in_time}) cannot be earlier than source_start ({self.source_start})"
            )

        if self.source_end is not None and self.out_time > self.source_end:
            raise ValueError(
                f"out_time ({self.out_time}) cannot be later than source_end ({self.source_end})"
            )

    @classmethod
    def unset(
        cls,
        *,
        source_start: Time = Time.zero(),
        source_end: Time | None = None,
        presentation_offset: Time = Time.zero(),
    ) -> SourceRange:
        """Create an unset source range for the given source boundaries."""
        return cls(
            in_time=None,
            out_time=None,
            source_start=source_start,
            source_end=source_end,
            presentation_offset=presentation_offset,
        )

    @classmethod
    def from_points(
        cls,
        in_time: Time,
        out_time: Time,
        *,
        source_start: Time = Time.zero(),
        source_end: Time | None = None,
        presentation_offset: Time = Time.zero(),
    ) -> SourceRange:
        """Create an active source range with validated in and out points."""
        return cls(
            in_time=in_time,
            out_time=out_time,
            source_start=source_start,
            source_end=source_end,
            presentation_offset=presentation_offset,
        )

    @classmethod
    def full_source(
        cls,
        source_start: Time,
        source_end: Time,
        *,
        presentation_offset: Time = Time.zero(),
    ) -> SourceRange:
        """Create an active range spanning the full source presentation duration."""
        return cls(
            in_time=source_start,
            out_time=source_end,
            source_start=source_start,
            source_end=source_end,
            presentation_offset=presentation_offset,
        )

    @property
    def is_set(self) -> bool:
        """True if both in_time and out_time are set."""
        return self.in_time is not None and self.out_time is not None

    @property
    def duration(self) -> Time | None:
        """Duration of the range if set, or None if unset."""
        if self.in_time is not None and self.out_time is not None:
            return self.out_time - self.in_time
        return None

    @property
    def time_range(self) -> TimeRange | None:
        """Return as a standard Movix TimeRange if set, or None if unset."""
        if self.in_time is not None and self.duration is not None:
            return TimeRange(start=self.in_time, duration=self.duration)
        return None

    def contains(self, position: Time) -> bool:
        """Check if a position falls within [in_time, out_time)."""
        if not isinstance(position, Time):
            return False
        if self.in_time is None or self.out_time is None:
            return False
        return self.in_time <= position < self.out_time

    def with_in_time(self, new_in: Time) -> SourceRange:
        """Return a new SourceRange with in_time updated, preserving bounds.

        If previously unset:
        - out_time becomes source_end if known.
        Raises ValueError if new_in would cause reversal (new_in >= out_time)
        or violate boundaries.
        """
        if not isinstance(new_in, Time):
            raise TypeError("new_in must be a Time instance")

        target_out = self.out_time
        if target_out is None:
            if self.source_end is None:
                raise ValueError("Cannot set In point on unset range without known source_end")
            target_out = self.source_end

        if new_in >= target_out:
            raise ValueError(
                f"New In point ({new_in}) must be strictly less than Out point ({target_out})"
            )

        return SourceRange(
            in_time=new_in,
            out_time=target_out,
            source_start=self.source_start,
            source_end=self.source_end,
            presentation_offset=self.presentation_offset,
        )

    def with_out_time(self, new_out: Time) -> SourceRange:
        """Return a new SourceRange with out_time updated, preserving bounds.

        If previously unset:
        - in_time becomes source_start.
        Raises ValueError if new_out would cause reversal (in_time >= new_out)
        or violate boundaries.
        """
        if not isinstance(new_out, Time):
            raise TypeError("new_out must be a Time instance")

        target_in = self.in_time
        if target_in is None:
            target_in = self.source_start

        if target_in >= new_out:
            raise ValueError(
                f"New Out point ({new_out}) must be strictly greater than In point ({target_in})"
            )

        return SourceRange(
            in_time=target_in,
            out_time=new_out,
            source_start=self.source_start,
            source_end=self.source_end,
            presentation_offset=self.presentation_offset,
        )

    def cleared_in(self) -> SourceRange:
        """Return the range with In reset to the source presentation start.

        Clearing one endpoint never unsets the other: the remaining Out stays
        exactly where the user put it, and no transport position moves
        (PM-REQ-042/PM-REQ-046). An unset range is returned unchanged because
        there is no endpoint to clear.
        """
        if self.in_time is None or self.out_time is None:
            return self
        if self.in_time == self.source_start:
            return self
        return SourceRange(
            in_time=self.source_start,
            out_time=self.out_time,
            source_start=self.source_start,
            source_end=self.source_end,
            presentation_offset=self.presentation_offset,
        )

    def cleared_out(self) -> SourceRange:
        """Return the range with Out reset to the source presentation end.

        Requires a known ``source_end``; a media stream without a provable end
        keeps its current Out rather than inventing one.
        """
        if self.in_time is None or self.out_time is None:
            return self
        if self.source_end is None:
            raise ValueError(
                "Cannot clear the Out point without a known source_end"
            )
        if self.out_time == self.source_end:
            return self
        return SourceRange(
            in_time=self.in_time,
            out_time=self.source_end,
            source_start=self.source_start,
            source_end=self.source_end,
            presentation_offset=self.presentation_offset,
        )

    def clear(self) -> SourceRange:
        """Return an unset SourceRange preserving source boundary metadata."""
        return SourceRange.unset(
            source_start=self.source_start,
            source_end=self.source_end,
            presentation_offset=self.presentation_offset,
        )


class SourceRangeSession:
    """Runtime-only session cache for Source Monitor In/Out ranges per (asset_id, stream_id).

    Implements OPEN-058 (Option B):
    - Ranges are per-tab session state keyed by exact (asset_id, stream_id).
    - Switching between asset/stream combinations restores their respective ranges.
    - Unset ranges are represented as None.
    - Setting In/Out with invalid endpoints is rejected and leaves the existing range unchanged.
    - Compatible Relink preserves ranges; Replace, stream reselect, changed, or
      incompatible media invalidate and clear the affected ranges.
    - Never mutates Project, history, dirty, or project revision.
    """

    def __init__(self) -> None:
        self._ranges: dict[tuple[str, str], SourceRange] = {}

    @property
    def range_count(self) -> int:
        """Number of active ranges currently stored."""
        return len(self._ranges)

    def has_range(self, asset_id: str, stream_id: str) -> bool:
        """True if an active (set) range exists for (asset_id, stream_id)."""
        key = (str(asset_id), str(stream_id))
        range_obj = self._ranges.get(key)
        return range_obj is not None and range_obj.is_set

    def get_range(self, asset_id: str, stream_id: str) -> SourceRange | None:
        """Retrieve the SourceRange for (asset_id, stream_id), or None if unset."""
        key = (str(asset_id), str(stream_id))
        range_obj = self._ranges.get(key)
        if range_obj is not None and range_obj.is_set:
            return range_obj
        return None

    def set_range(
        self,
        asset_id: str,
        stream_id: str,
        source_range: SourceRange | None,
    ) -> None:
        """Set or remove the SourceRange for (asset_id, stream_id)."""
        key = (str(asset_id), str(stream_id))
        if source_range is None or not source_range.is_set:
            self._ranges.pop(key, None)
        else:
            self._ranges[key] = source_range

    def set_in_point(
        self,
        asset_id: str,
        stream_id: str,
        in_time: Time,
        *,
        source_start: Time,
        source_end: Time,
        presentation_offset: Time = Time.zero(),
    ) -> SourceRange:
        """Update the In point for (asset_id, stream_id).

        If the new In point is invalid (reversal, equal, out of bounds), raises
        ValueError and preserves the existing range without mutation.
        """
        key = (str(asset_id), str(stream_id))
        current = self._ranges.get(key)
        if current is None:
            current = SourceRange.unset(
                source_start=source_start,
                source_end=source_end,
                presentation_offset=presentation_offset,
            )

        updated = current.with_in_time(in_time)
        self._ranges[key] = updated
        return updated

    def set_out_point(
        self,
        asset_id: str,
        stream_id: str,
        out_time: Time,
        *,
        source_start: Time,
        source_end: Time,
        presentation_offset: Time = Time.zero(),
    ) -> SourceRange:
        """Update the Out point for (asset_id, stream_id).

        If the new Out point is invalid (reversal, equal, out of bounds), raises
        ValueError and preserves the existing range without mutation.
        """
        key = (str(asset_id), str(stream_id))
        current = self._ranges.get(key)
        if current is None:
            current = SourceRange.unset(
                source_start=source_start,
                source_end=source_end,
                presentation_offset=presentation_offset,
            )

        updated = current.with_out_time(out_time)
        self._ranges[key] = updated
        return updated

    def clear_in_point(
        self, asset_id: str, stream_id: str
    ) -> SourceRange | None:
        """Reset only the In endpoint of one stored range to the source start.

        Returns the updated range, or ``None`` when no set range exists (a
        range is either fully set or unset, so there is nothing to clear).
        """
        key = (str(asset_id), str(stream_id))
        current = self._ranges.get(key)
        if current is None or not current.is_set:
            return None
        updated = current.cleared_in()
        self._ranges[key] = updated
        return updated

    def clear_out_point(
        self, asset_id: str, stream_id: str
    ) -> SourceRange | None:
        """Reset only the Out endpoint of one stored range to the source end."""
        key = (str(asset_id), str(stream_id))
        current = self._ranges.get(key)
        if current is None or not current.is_set:
            return None
        updated = current.cleared_out()
        self._ranges[key] = updated
        return updated

    def clear_range(self, asset_id: str, stream_id: str) -> None:
        """Clear the range for (asset_id, stream_id), making it unset."""
        key = (str(asset_id), str(stream_id))
        self._ranges.pop(key, None)

    def invalidate_for_asset(self, asset_id: str, *, reason: str = "") -> int:
        """Invalidate and remove all ranges associated with asset_id."""
        target_id = str(asset_id)
        keys_to_remove = [k for k in self._ranges if k[0] == target_id]
        for key in keys_to_remove:
            del self._ranges[key]
        return len(keys_to_remove)

    def handle_changed(self, asset_id: str) -> None:
        """Media content changed -> invalidate ranges for this asset."""
        self.invalidate_for_asset(asset_id, reason="media_changed")

    def handle_replace(self, asset_id: str) -> None:
        """Asset replaced with new media -> clear ranges per OPEN-058."""
        self.invalidate_for_asset(asset_id, reason="media_replaced")

    def handle_stream_reselect(self, asset_id: str) -> None:
        """Stream selection or bindings changed -> clear ranges per OPEN-058."""
        self.invalidate_for_asset(asset_id, reason="streams_reselected")

    def handle_relink(
        self,
        asset_id: str,
        *,
        is_compatible: bool,
        baseline_unchanged: bool,
    ) -> bool:
        """Handle Relink for asset_id per OPEN-058.

        Only compatible Relink where expected media baseline is unchanged preserves
        ranges; otherwise ranges are cleared.
        Returns True if ranges were preserved, False if cleared.
        """
        if is_compatible and baseline_unchanged:
            return True
        self.invalidate_for_asset(asset_id, reason="incompatible_relink")
        return False

    def clear_all(self) -> None:
        """Clear all ranges (e.g. on tab close or session reset)."""
        self._ranges.clear()

    def all_ranges(self) -> dict[tuple[str, str], SourceRange]:
        """Return a copy of all active ranges."""
        return dict(self._ranges)


__all__ = [
    "SourceRange",
    "SourceRangeSession",
]
