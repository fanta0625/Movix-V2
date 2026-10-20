"""Caption delivery readiness for burn-in and SRT sidecar.

Owner: movix.export. Burn-in reliability and sidecar deliverability are two
independent questions: only a burn-in with an explicitly selected main track,
at least one cue, an available font and full glyph coverage is reliable, while
the SRT sidecar only needs text and exact time. A missing font never blocks a
textually valid sidecar and a deliverable sidecar never implies a reliable
burn-in.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum

from movix.core import (
    CaptionFont,
    CaptionTrack,
    EntityId,
    Project,
)

__all__ = (
    "CaptionBurnInReadiness",
    "CaptionBurnInBlockReason",
    "CaptionSidecarReadiness",
    "CaptionSidecarBlockReason",
    "evaluate_caption_burn_in",
    "evaluate_caption_sidecar",
)


class CaptionBurnInBlockReason(str, Enum):
    """Stable reason tokens; UI maps them, never parses English text."""

    NO_MAIN_TRACK = "caption_burn_in_no_main_track"
    EMPTY_TRACK = "caption_burn_in_empty_track"
    FONT_MISSING = "caption_burn_in_font_missing"
    GLYPH_MISSING = "caption_burn_in_glyph_missing"
    FONT_OBSERVER_UNAVAILABLE = "caption_burn_in_font_observer_unavailable"


class CaptionSidecarBlockReason(str, Enum):
    NO_MAIN_TRACK = "caption_sidecar_no_main_track"
    EMPTY_TRACK = "caption_sidecar_empty_track"


@dataclass(frozen=True, slots=True)
class CaptionBurnInReadiness:
    ready: bool
    reason: CaptionBurnInBlockReason | None
    track_id: EntityId | None
    language_tag: str | None
    cue_count: int
    affected_cue_ids: tuple[EntityId, ...] = ()
    missing_glyphs: tuple[int, ...] = ()
    font_available: bool = False


@dataclass(frozen=True, slots=True)
class CaptionSidecarReadiness:
    ready: bool
    reason: CaptionSidecarBlockReason | None
    track_id: EntityId | None
    language_tag: str | None
    cue_count: int


def _main_caption_track(project: Project) -> CaptionTrack | None:
    track_id = project.sequence.main_caption_track_id
    if track_id is None:
        return None
    return project.timeline.get_track(track_id).caption


def evaluate_caption_burn_in(
    project: Project,
    *,
    font_observer: Callable[[CaptionFont], object] | None = None,
    glyph_checker: Callable[
        [CaptionFont, Sequence[str]], Sequence[int]
    ] | None = None,
) -> CaptionBurnInReadiness:
    """Evaluate whether the current main track may be burned in reliably."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    track_id = project.sequence.main_caption_track_id
    track = None if track_id is None else project.timeline.get_track(track_id)
    caption = None if track is None else track.caption
    if caption is None:
        return CaptionBurnInReadiness(
            ready=False,
            reason=CaptionBurnInBlockReason.NO_MAIN_TRACK,
            track_id=None,
            language_tag=None,
            cue_count=0,
        )
    if not caption.cues:
        return CaptionBurnInReadiness(
            ready=False,
            reason=CaptionBurnInBlockReason.EMPTY_TRACK,
            track_id=track.id,
            language_tag=caption.language.tag,
            cue_count=0,
        )
    if font_observer is None or glyph_checker is None:
        try:
            from movix.media.caption_rendering import (
                caption_missing_glyphs,
                observe_caption_font,
            )
        except Exception:
            return CaptionBurnInReadiness(
                ready=False,
                reason=CaptionBurnInBlockReason.FONT_OBSERVER_UNAVAILABLE,
                track_id=track.id,
                language_tag=caption.language.tag,
                cue_count=len(caption.cues),
                font_available=False,
            )
        font_observer = font_observer or observe_caption_font
        glyph_checker = glyph_checker or caption_missing_glyphs
    try:
        observation = font_observer(caption.style.font)
    except Exception:
        return CaptionBurnInReadiness(
            ready=False,
            reason=CaptionBurnInBlockReason.FONT_OBSERVER_UNAVAILABLE,
            track_id=track.id,
            language_tag=caption.language.tag,
            cue_count=len(caption.cues),
            font_available=False,
        )
    available = bool(getattr(observation, "available", False))
    if not available:
        return CaptionBurnInReadiness(
            ready=False,
            reason=CaptionBurnInBlockReason.FONT_MISSING,
            track_id=track.id,
            language_tag=caption.language.tag,
            cue_count=len(caption.cues),
            affected_cue_ids=tuple(cue.id for cue in caption.cues),
            font_available=False,
        )
    missing: set[int] = set()
    affected: list[EntityId] = []
    for cue in caption.cues:
        codes = tuple(int(value) for value in glyph_checker(caption.style.font, [cue.text]))
        if codes:
            missing.update(codes)
            affected.append(cue.id)
    if missing:
        return CaptionBurnInReadiness(
            ready=False,
            reason=CaptionBurnInBlockReason.GLYPH_MISSING,
            track_id=track.id,
            language_tag=caption.language.tag,
            cue_count=len(caption.cues),
            affected_cue_ids=tuple(affected),
            missing_glyphs=tuple(sorted(missing)),
            font_available=True,
        )
    return CaptionBurnInReadiness(
        ready=True,
        reason=None,
        track_id=track.id,
        language_tag=caption.language.tag,
        cue_count=len(caption.cues),
        font_available=True,
    )


def evaluate_caption_sidecar(project: Project) -> CaptionSidecarReadiness:
    """Evaluate sidecar deliverability: text and exact time only."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    track_id = project.sequence.main_caption_track_id
    track = None if track_id is None else project.timeline.get_track(track_id)
    caption = None if track is None else track.caption
    if caption is None:
        return CaptionSidecarReadiness(
            ready=False,
            reason=CaptionSidecarBlockReason.NO_MAIN_TRACK,
            track_id=None,
            language_tag=None,
            cue_count=0,
        )
    if not caption.cues:
        return CaptionSidecarReadiness(
            ready=False,
            reason=CaptionSidecarBlockReason.EMPTY_TRACK,
            track_id=track.id,
            language_tag=caption.language.tag,
            cue_count=0,
        )
    return CaptionSidecarReadiness(
        ready=True,
        reason=None,
        track_id=track.id,
        language_tag=caption.language.tag,
        cue_count=len(caption.cues),
    )
