from __future__ import annotations

from fractions import Fraction
from dataclasses import dataclass
from enum import Enum
from typing import TypeAlias

from movix.core import (
    AudioElementEffects,
    AudioLimiter,
    AudioFadeEnvelope,
    ContainerStreamBinding,
    EntityId,
    LocalSemanticMediaTarget,
    Time,
    TimeRange,
)
from movix.program import ProgramEvaluationSuccess


class PreviewAudioSilenceReason(str, Enum):
    CANONICAL_SILENCE = "canonical_silence"


@dataclass(frozen=True, slots=True)
class ResolvedPreviewAudioContent:
    timeline_id: EntityId
    timeline_range: TimeRange
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    media_target: LocalSemanticMediaTarget
    source_range: TimeRange
    asset_presentation_range: TimeRange
    source_sample_rate: int | None
    binding: ContainerStreamBinding | None
    physical_first_presentation_time: Time
    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None
    fade: AudioFadeEnvelope | None = None
    speed: Fraction = Fraction(1)
    element_id: EntityId = ""
    effects: AudioElementEffects | None = None
    limiter: AudioLimiter = AudioLimiter()


@dataclass(frozen=True, slots=True)
class ResolvedPreviewAudioSilence:
    timeline_id: EntityId
    timeline_range: TimeRange
    reason: PreviewAudioSilenceReason


@dataclass(frozen=True, slots=True)
class ResolvedPreviewAudioMix:
    """Two or more ordered contributions that must be summed by the shared DSP."""

    timeline_id: EntityId
    timeline_range: TimeRange
    contributions: tuple[ResolvedPreviewAudioContent, ...]
    limiter: AudioLimiter = AudioLimiter()

    def __post_init__(self) -> None:
        contributions = tuple(self.contributions)
        if len(contributions) < 2:
            raise ValueError(
                "Preview audio mix requires at least two contributions"
            )
        if any(
            not isinstance(value, ResolvedPreviewAudioContent)
            for value in contributions
        ):
            raise TypeError(
                "Preview audio mix contributions must be resolved content"
            )
        if any(
            value.timeline_id != self.timeline_id
            or value.timeline_range != self.timeline_range
            for value in contributions
        ):
            raise ValueError(
                "Preview audio mix contributions must share one exact range"
            )
        object.__setattr__(self, "contributions", contributions)


@dataclass(frozen=True, slots=True)
class ResolvedPreviewOutsideTimeline:
    timeline_id: EntityId
    timeline_time: Time
    timeline_duration: Time


PreviewAudioResolution: TypeAlias = (
    ResolvedPreviewAudioContent
    | ResolvedPreviewAudioMix
    | ResolvedPreviewAudioSilence
    | ResolvedPreviewOutsideTimeline
)


def resolve_preview_audio_at(
    program: ProgramEvaluationSuccess,
    at: Time,
) -> PreviewAudioResolution:
    """Resolve audio solely from one admitted FULL Program window."""
    from ._program_preview import (
        _ProgramPreviewProjection,
        compile_full_program_window,
    )

    projection = _ProgramPreviewProjection(
        program,
        compile_full_program_window(program),
    )
    return projection.resolve_audio_at(at)


def has_future_preview_audio(
    program: ProgramEvaluationSuccess,
    at: Time = Time.zero(),
) -> bool:
    """Return whether an admitted FULL Program has audio after ``at``."""
    from ._program_preview import compile_full_program_window

    return compile_full_program_window(program).has_future_audio(at)


__all__ = [
    "PreviewAudioResolution",
    "PreviewAudioSilenceReason",
    "ResolvedPreviewAudioContent",
    "ResolvedPreviewAudioMix",
    "ResolvedPreviewAudioSilence",
    "ResolvedPreviewOutsideTimeline",
    "has_future_preview_audio",
    "resolve_preview_audio_at",
]
