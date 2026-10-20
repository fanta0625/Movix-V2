"""Caption batch checks and split-text planning (app-owned, non-mutating).

Owner: movix.app. These are pure planning/validation helpers used by the
Workspace UI before it submits one ProjectEditRequest. They never modify the
Project, history, dirty or revision.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from movix.core import (
    CaptionCue,
    CaptionTrack,
    EntityId,
    FrameRate,
    Time,
    TimeRange,
)

__all__ = (
    "CaptionCheckCode",
    "CaptionCheckFinding",
    "CaptionCheckResult",
    "check_caption_track",
    "plan_caption_split_text",
)

_WORD_BREAK = re.compile(r"[\s\u3000\u3001\u3002\uff0c\uff01\uff1f\uff1b\uff1a]")


class CaptionCheckCode(str, Enum):
    EMPTY_TEXT = "caption_check_empty_text"
    NON_POSITIVE_RANGE = "caption_check_non_positive_range"
    FRAME_MISALIGNED = "caption_check_frame_misaligned"
    OUT_OF_PROGRAM_RANGE = "caption_check_out_of_program_range"
    OVERLAP = "caption_check_overlap"
    VERY_SHORT = "caption_check_very_short"
    INVALID_TEXT = "caption_check_invalid_text"


@dataclass(frozen=True, slots=True)
class CaptionCheckFinding:
    code: CaptionCheckCode
    cue_ids: tuple[EntityId, ...]
    detail: str


@dataclass(frozen=True, slots=True)
class CaptionCheckResult:
    findings: tuple[CaptionCheckFinding, ...]
    checked_cue_count: int

    @property
    def clean(self) -> bool:
        return not self.findings


def check_caption_track(
    caption: CaptionTrack,
    *,
    edit_rate: FrameRate,
    program_duration: Time,
    very_short_frames: int = 10,
) -> CaptionCheckResult:
    """Run the non-mutating P1 caption checks on one Caption Track.

    The short-duration threshold is an explicit inspection threshold, never an
    automatic edit: findings only report and locate cues.
    """

    if not isinstance(caption, CaptionTrack):
        raise TypeError("caption must be a CaptionTrack")
    findings: list[CaptionCheckFinding] = []
    ordered = sorted(caption.cues, key=lambda cue: (cue.start, cue.id))
    for cue in ordered:
        if not cue.text.strip():
            findings.append(
                CaptionCheckFinding(
                    CaptionCheckCode.EMPTY_TEXT, (cue.id,), "empty text"
                )
            )
        if cue.duration <= Time.zero():
            findings.append(
                CaptionCheckFinding(
                    CaptionCheckCode.NON_POSITIVE_RANGE,
                    (cue.id,),
                    "non-positive duration",
                )
            )
        elif not edit_rate.is_aligned(cue.start) or not edit_rate.is_aligned(
            cue.end
        ):
            findings.append(
                CaptionCheckFinding(
                    CaptionCheckCode.FRAME_MISALIGNED,
                    (cue.id,),
                    "boundary not aligned to the edit rate",
                )
            )
        if program_duration > Time.zero() and cue.end > program_duration:
            findings.append(
                CaptionCheckFinding(
                    CaptionCheckCode.OUT_OF_PROGRAM_RANGE,
                    (cue.id,),
                    "cue ends after the current Program end",
                )
            )
        if (
            cue.duration > Time.zero()
            and cue.duration < Time.frames(very_short_frames, edit_rate)
        ):
            findings.append(
                CaptionCheckFinding(
                    CaptionCheckCode.VERY_SHORT,
                    (cue.id,),
                    f"shorter than {very_short_frames} frames",
                )
            )
    for previous, current in zip(ordered, ordered[1:]):
        if previous.timeline_range.overlaps(current.timeline_range):
            findings.append(
                CaptionCheckFinding(
                    CaptionCheckCode.OVERLAP,
                    (previous.id, current.id),
                    "overlapping cues on the same track",
                )
            )
    return CaptionCheckResult(tuple(findings), len(ordered))


def plan_caption_split_text(
    text: str,
    *,
    cue_range: TimeRange,
    at: Time,
    minimum_characters: int = 1,
) -> tuple[str, str] | None:
    """Split cue text at a visible, lossless boundary near the split time.

    The split point is chosen by time ratio, snapped to the nearest whitespace
    or CJK punctuation boundary, and never drops or duplicates a character:
    left + right is exactly the original text after trimming the boundary
    separator on each side. Returns None when either side would become empty,
    so the UI must ask the user for an explicit text assignment instead.
    """

    if not isinstance(text, str) or not text.strip():
        return None
    if not isinstance(cue_range, TimeRange) or not cue_range.contains(at):
        return None
    total = cue_range.duration.to_fraction()
    if total <= 0:
        return None
    ratio = (at - cue_range.start).to_fraction() / total
    target = int(Fraction(len(text)) * ratio + Fraction(1, 2))
    candidates = [
        index
        for index, character in enumerate(text)
        if _WORD_BREAK.match(character)
    ]
    def _distance(index: int) -> tuple[int, int]:
        return (abs(index - target), index)

    if candidates:
        boundary = min(candidates, key=_distance)
    else:
        boundary = min(max(target, 1), len(text) - 1)
    left = text[:boundary].rstrip()
    right = text[boundary:].lstrip()
    if len(left) < minimum_characters or len(right) < minimum_characters:
        # Try the nearest usable boundary instead of guessing one side empty.
        usable = [
            index
            for index in candidates
            if text[:index].strip() and text[index:].strip()
        ]
        if not usable:
            return None
        boundary = min(usable, key=_distance)
        left = text[:boundary].rstrip()
        right = text[boundary:].lstrip()
    if not left or not right:
        return None
    return left, right
