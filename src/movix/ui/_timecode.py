"""Frame-based timecode for the Program and Source monitor position readouts.

Owner: ``movix.ui`` (private). A professional ``HH:MM:SS:FF`` label is a
projection of one exact :class:`~movix.core.Time` at one exact
:class:`~movix.core.FrameRate`; it is never a second time truth and never a
rounded float. This module is the single formatter/parser for that format, so
the Program readout, the Program position input and the Source record-time
readout cannot disagree.

The label is *not* hard-coded to ``30/1``. Two facts come from the edit rate:

- The frame field counts whole edit frames of the current rate, so
  ``Time.frames(n, rate)`` always round-trips through its own label.
- The seconds field is derived from the label rate, which is the smallest
  integer frame count per second of the current rate (``30`` for ``30/1`` and
  for ``30000/1001``, ``24`` for ``24000/1001``, ``60`` for ``60000/1001``).
  That is the standard non-drop labelling of a fractional rate.

Drop-frame labelling (``;`` separators, skipped frame *numbers*) is deliberately
**not** implemented: no accepted Movix Contract defines a drop-frame rule yet,
so such input is rejected with an explicit reason instead of being guessed. A
future drop-frame mode extends this module with its own label rate and parse
rule; the logical position stays ``Time`` and does not change.

Owner facts (never Project data, never persisted):
``_format_timecode`` renders the current accepted position; ``_parse_timecode``
returns one exact ``Time`` or a closed problem token that the Qt panels
translate. Nothing here reads media metadata, Project text or QML state.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from movix.core import FrameRate, Time

__all__: list[str] = []

# Closed problem tokens of one rejected position input. They are locale-free
# identities: the owning panel maps each token to its translated message.
TIMECODE_PROBLEM_INVALID_TEXT = "invalid_text"
TIMECODE_PROBLEM_FRAME_OUT_OF_RANGE = "frame_out_of_range"
TIMECODE_PROBLEM_FIELD_OUT_OF_RANGE = "field_out_of_range"
TIMECODE_PROBLEM_OUT_OF_RANGE = "out_of_range"
TIMECODE_PROBLEM_NOT_EXACT = "not_exact"
TIMECODE_PROBLEM_DROP_FRAME_UNSUPPORTED = "drop_frame_unsupported"

# Every accepted label is a time of day, so no legal Program position wraps
# past 24 hours. This is the addressable range of the format, not a Program
# length: a Sequence shorter than that keeps its own EOS.
_MAX_LABEL_HOURS = 24
_MAX_FIELD_COUNT = 4
_MIN_FIELD_COUNT = 2


@dataclass(frozen=True, slots=True)
class _TimecodeParse:
    """One parsed position input: an accepted exact time or one problem."""

    at: Time | None
    problem: str | None = None
    # A negative label is the only input PM-REQ-055 normalizes instead of
    # rejecting: the accepted position is the Program start and the caller must
    # report the normalization to the user.
    normalized_from_negative: bool = False

    def __post_init__(self) -> None:
        if self.at is not None and not isinstance(self.at, Time):
            raise TypeError("at must be a Time or None")
        if (self.at is None) == (self.problem is None):
            raise ValueError("a parse result has exactly one of at or problem")
        if not isinstance(self.normalized_from_negative, bool):
            raise TypeError("normalized_from_negative must be a bool")
        if self.normalized_from_negative and (
            self.at is None or self.at != Time.zero()
        ):
            raise ValueError(
                "a normalized negative label resolves to the Program start"
            )


def _timecode_label_rate(edit_rate: FrameRate) -> int:
    """The integer frames per second of the current edit rate's label."""

    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")
    return -(-edit_rate.numerator // edit_rate.denominator)


def _format_timecode(at: Time, edit_rate: FrameRate) -> str:
    """Render one exact time as ``HH:MM:SS:FF`` at the current edit rate.

    The frame field floors to the current frame grid, exactly like the Program
    transport's own frame ownership; a time that is already on the grid keeps
    its exact value. Negative input (never an accepted Program position) is
    rendered with a leading ``-`` so a broken projection stays visible instead
    of silently reading as a positive time.
    """

    if not isinstance(at, Time):
        raise TypeError("at must be a Time")
    label_rate = _timecode_label_rate(edit_rate)
    frames = _frame_count(at.to_fraction(), edit_rate)
    sign = "-" if frames < 0 else ""
    frames = abs(frames)
    seconds, frame_field = divmod(frames, label_rate)
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return (
        f"{sign}{hours:02d}:{minutes:02d}:{seconds:02d}:{frame_field:02d}"
    )


def _parse_timecode(text: str, edit_rate: FrameRate) -> _TimecodeParse:
    """Parse one position label into an exact time at the current edit rate.

    Accepted forms (all colon separated, frame field last, case irrelevant
    because only digits are allowed): ``HH:MM:SS:FF``, ``MM:SS:FF`` and
    ``SS:FF``. Omitted leading fields are zero, which keeps a short label
    unambiguous while every accepted label is the same logical position as its
    long form.

    Rejections are closed tokens, never guesses: non-digits, an unknown number
    of fields, a minute/second field of 60 or more, a frame field outside the
    current edit rate, an hour field past the format's 24 hours, a ``;``
    drop-frame separator, or a label that does not land exactly on the current
    time grid. A negative label normalizes to the Program start and reports the
    normalization (PM-REQ-055).
    """

    if not isinstance(text, str):
        raise TypeError("text must be a str")
    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")
    label_rate = _timecode_label_rate(edit_rate)
    candidate = text.strip()
    negative = candidate.startswith("-")
    if negative:
        candidate = candidate[1:].strip()
    if not candidate:
        return _TimecodeParse(None, TIMECODE_PROBLEM_INVALID_TEXT)
    if ";" in candidate:
        return _TimecodeParse(None, TIMECODE_PROBLEM_DROP_FRAME_UNSUPPORTED)
    fields = candidate.split(":")
    if not _MIN_FIELD_COUNT <= len(fields) <= _MAX_FIELD_COUNT:
        return _TimecodeParse(None, TIMECODE_PROBLEM_INVALID_TEXT)
    if any(not field.isascii() or not field.isdigit() for field in fields):
        return _TimecodeParse(None, TIMECODE_PROBLEM_INVALID_TEXT)
    values = [int(field) for field in fields]
    frame_field = values[-1]
    seconds_field = values[-2]
    minutes_field = values[-3] if len(values) >= 3 else 0
    hours_field = values[-4] if len(values) == 4 else 0
    if frame_field >= label_rate:
        return _TimecodeParse(None, TIMECODE_PROBLEM_FRAME_OUT_OF_RANGE)
    if seconds_field >= 60 or minutes_field >= 60:
        return _TimecodeParse(None, TIMECODE_PROBLEM_FIELD_OUT_OF_RANGE)
    if hours_field >= _MAX_LABEL_HOURS:
        return _TimecodeParse(None, TIMECODE_PROBLEM_OUT_OF_RANGE)
    total_seconds = hours_field * 3600 + minutes_field * 60 + seconds_field
    total_frames = total_seconds * label_rate + frame_field
    if negative:
        return _TimecodeParse(Time.zero(), normalized_from_negative=True)
    at = Time.frames(total_frames, edit_rate)
    if not edit_rate.is_aligned(at):
        return _TimecodeParse(None, TIMECODE_PROBLEM_NOT_EXACT)
    return _TimecodeParse(at)


def _frame_count(value: Fraction, edit_rate: FrameRate) -> int:
    """Floor one exact time to whole edit frames without using a float."""

    scaled = value * Fraction(edit_rate.numerator, edit_rate.denominator)
    return scaled.numerator // scaled.denominator
