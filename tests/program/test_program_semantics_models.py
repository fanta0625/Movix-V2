from __future__ import annotations

from dataclasses import fields
from fractions import Fraction

import pytest

from movix.core import (
    ConformPolicy,
    FrameRate,
    ProgramCanvas,
    StreamKind,
    Time,
    TimeRange,
)
from movix.program import (
    PROGRAM_SEMANTICS_VERSION,
    ProgramAlignment,
    ProgramAudioSpan,
    ProgramBackground,
    ProgramCapabilityKind,
    ProgramCapabilityRequirement,
    ProgramCanvasIntent,
    ProgramContentKind,
    ProgramHeader,
    ProgramInstantAudio,
    ProgramInstantSemantics,
    ProgramFitMode,
    ProgramSegment,
    ProgramSourceKey,
    ProgramTimeState,
    ProgramVideoSpan,
)


AUDIO_SOURCE = ProgramSourceKey("asset-audio", "stream-audio", StreamKind.AUDIO)
VIDEO_SOURCE = ProgramSourceKey("asset-video", "stream-video", StreamKind.VIDEO)
BASE_RANGE = TimeRange(Time.zero(), Time.seconds(1))


def _audio_span() -> ProgramAudioSpan:
    return ProgramAudioSpan(
        track_id="audio-track",
        clip_id="audio-clip",
        element_id="audio-element",
        source=AUDIO_SOURCE,
        timeline_range=BASE_RANGE,
        source_range=BASE_RANGE,
    )


def _video_span() -> ProgramVideoSpan:
    return ProgramVideoSpan(
        track_id="video-track",
        clip_id="video-clip",
        element_id="video-element",
        source=VIDEO_SOURCE,
        timeline_range=BASE_RANGE,
        source_range=BASE_RANGE,
        conform=ConformPolicy.NONE,
    )


def _header() -> ProgramHeader:
    return ProgramHeader(
        semantics_version=PROGRAM_SEMANTICS_VERSION,
        program_start=Time.zero(),
        content_end=Time.seconds(1),
        eos=Time.seconds(1),
        edit_rate=FrameRate(25, 1),
        canvas_intent=ProgramCanvasIntent(
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            fit_mode=ProgramFitMode.FIT,
            alignment=ProgramAlignment.CENTER,
            background=ProgramBackground.BLACK,
            crop=False,
            stretch=False,
        ),
    )


def test_audio_dtos_have_no_link_or_associated_video_fields() -> None:
    span = _audio_span()
    instant = ProgramInstantAudio(
        track_id=span.track_id,
        clip_id=span.clip_id,
        element_id=span.element_id,
        source=span.source,
        program_time=Time(1, 2),
        source_time=Time(1, 2),
    )
    assert tuple(field.name for field in fields(ProgramAudioSpan)) == (
        "track_id",
        "clip_id",
        "element_id",
        "source",
        "timeline_range",
        "source_range",
    )
    assert tuple(field.name for field in fields(ProgramInstantAudio)) == (
        "track_id",
        "clip_id",
        "element_id",
        "source",
        "program_time",
        "source_time",
    )
    assert not hasattr(span, "link_id")
    assert not hasattr(span, "linked_video_source")
    assert not hasattr(instant, "kind")


@pytest.mark.parametrize(
    ("video", "contributions", "kind"),
    (
        (None, (), ProgramContentKind.GAP),
        (None, (_audio_span(),), ProgramContentKind.AUDIO_ONLY),
        (_video_span(), (), ProgramContentKind.VIDEO_ONLY),
        (_video_span(), (_audio_span(),), ProgramContentKind.VIDEO_AUDIO),
    ),
)
def test_segment_content_kind_is_derived_from_optional_video_and_tuple(
    video: ProgramVideoSpan | None,
    contributions: tuple[ProgramAudioSpan, ...],
    kind: ProgramContentKind,
) -> None:
    segment = ProgramSegment(BASE_RANGE, kind, video, contributions)
    assert segment.content_kind is kind


def test_segment_rejects_content_kind_that_does_not_match_contributions() -> None:
    with pytest.raises(ValueError, match="content_kind"):
        ProgramSegment(
            BASE_RANGE,
            ProgramContentKind.VIDEO_ONLY,
            None,
            (_audio_span(),),
        )


def test_instant_audio_only_content_and_gap_use_empty_tuple_for_silence() -> None:
    header = _header()
    contribution = ProgramInstantAudio(
        track_id="audio-track",
        clip_id="audio-clip",
        element_id="audio-element",
        source=AUDIO_SOURCE,
        program_time=Time(1, 2),
        source_time=Time(1, 2),
    )
    content = ProgramInstantSemantics(
        header=header,
        at=Time(1, 2),
        state=ProgramTimeState.CONTENT,
        content_kind=ProgramContentKind.AUDIO_ONLY,
        video=None,
        audio_contributions=(contribution,),
    )
    gap = ProgramInstantSemantics(
        header=header,
        at=Time.zero(),
        state=ProgramTimeState.GAP,
        content_kind=ProgramContentKind.GAP,
        video=None,
        audio_contributions=(),
    )
    assert content.audio_contributions == (contribution,)
    assert gap.audio_contributions == ()


def test_mix_capability_is_source_free_and_old_mapping_is_not_public() -> None:
    requirement = ProgramCapabilityRequirement(
        kind=ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX,
    )
    assert requirement.source is None
    with pytest.raises(ValueError, match="forbids populated fields"):
        ProgramCapabilityRequirement(
            kind=ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX,
            source=AUDIO_SOURCE,
        )
