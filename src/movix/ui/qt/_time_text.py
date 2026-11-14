"""The one user-facing millisecond time text of the desktop panels.

Preview record ranges, the Source Monitor presentation readout, voiceover
recording/candidate durations and the media-removal summary all print an exact
``Time`` as ``[-][HH:]MM:SS.mmm``: hours are omitted while they are zero, the
millisecond field is the one half-up rounding of the exact value and a negative
time keeps its sign.  The text is a technical readout, so it is never
translated and never localised.

This is *not* the frame timecode of ``movix.ui._timecode``: that owner prints
``HH:MM:SS:FF`` from the Sequence edit rate, and neither format may stand in
for the other.
"""

from __future__ import annotations

from movix.core import Time

_MILLISECONDS_PER_HOUR = 3_600_000
_MILLISECONDS_PER_MINUTE = 60_000
_MILLISECONDS_PER_SECOND = 1_000


def format_milliseconds_time(time: Time) -> str:
    """Format one exact time as ``[-][HH:]MM:SS.mmm`` without float drift."""

    if not isinstance(time, Time):
        raise TypeError("time must be a Time")
    value = time.to_fraction()
    sign = "-" if value < 0 else ""
    scaled = abs(value) * _MILLISECONDS_PER_SECOND
    milliseconds, remainder = divmod(scaled.numerator, scaled.denominator)
    if remainder * 2 >= scaled.denominator:
        milliseconds += 1
    hours, remainder_ms = divmod(milliseconds, _MILLISECONDS_PER_HOUR)
    minutes, remainder_ms = divmod(remainder_ms, _MILLISECONDS_PER_MINUTE)
    seconds, milliseconds = divmod(remainder_ms, _MILLISECONDS_PER_SECOND)
    hour_prefix = f"{hours:02d}:" if hours else ""
    return f"{sign}{hour_prefix}{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


__all__ = ["format_milliseconds_time"]
