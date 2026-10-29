from __future__ import annotations

from dataclasses import fields
from fractions import Fraction

import pytest

from movix.core import (
    ClipBlendMode,
    ClipTransform,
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
    ProgramInstantVideo,
    ProgramSegment,
    ProgramSourceKey,
    ProgramTimeState,
    ProgramVideoLayer,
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


def _video_layer() -> ProgramVideoLayer:
    return ProgramVideoLayer(
        track_id="video-track",
        clip_id="video-clip",
        element_id="video-element",
        source=VIDEO_SOURCE,
        timeline_range=BASE_RANGE,
        source_range=BASE_RANGE,
        conform=ConformPolicy.NONE,
        transform=ClipTransform(),
        opacity=Fraction(1),
        blend_mode=ClipBlendMode.NORMAL,
    )


def _instant_video() -> ProgramInstantVideo:
    return ProgramInstantVideo(
        track_id="video-track",
        clip_id="video-clip",
        element_id="video-element",
        source=VIDEO_SOURCE,
        frame_time=Time.zero(),
        source_time=Time.zero(),
        sample_time=Time.zero(),
        source_frame=0,
        conform=ConformPolicy.NONE,
        transform=ClipTransform(),
        opacity=Fraction(1),
        blend_mode=ClipBlendMode.NORMAL,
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
            alignment=ProgramAlignment.CENTER,
            background=ProgramBackground.BLACK,
        ),
    )


def test_video_layer_carries_compositing_and_has_no_fit_fields() -> None:
    layer = _video_layer()
    assert tuple(field.name for field in fields(ProgramVideoLayer)) == (
        "track_id",
        "clip_id",
        "element_id",
        "source",
        "timeline_range",
        "source_range",
        "conform",
        "transform",
        "opacity",
        "blend_mode",
        "effects",
        "color",
        "lut",
        "transition_id",
        "mix_weight",
        "fade_color",
        "speed",
        "hold",
    )
    assert layer.transform == ClipTransform()
    assert layer.opacity == Fraction(1)
    assert layer.blend_mode is ClipBlendMode.NORMAL
    assert layer.transition_id is None
    assert layer.mix_weight == Fraction(1)
    assert layer.fade_color is None
    assert not hasattr(ProgramCanvasIntent, "fit_mode")
    assert "ProgramFitMode" not in ProgramCanvasIntent.__annotations__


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
        "level_db",
        "channels",
        "fade",
        "speed",
        "effects",
    )
    assert tuple(field.name for field in fields(ProgramInstantAudio)) == (
        "track_id",
        "clip_id",
        "element_id",
        "source",
        "program_time",
        "source_time",
        "level_db",
        "channels",
        "fade",
        "effects",
    )
    assert not hasattr(span, "link_id")
    assert not hasattr(span, "linked_video_source")
    assert not hasattr(instant, "kind")


@pytest.mark.parametrize(
    ("layers", "contributions", "kind"),
    (
        ((), (), ProgramContentKind.GAP),
        ((), (_audio_span(),), ProgramContentKind.AUDIO_ONLY),
        ((_video_layer(),), (), ProgramContentKind.VIDEO_ONLY),
        (
            (_video_layer(),),
            (_audio_span(),),
            ProgramContentKind.VIDEO_AUDIO,
        ),
    ),
)
def test_segment_content_kind_is_derived_from_layer_tuple(
    layers: tuple[ProgramVideoLayer, ...],
    contributions: tuple[ProgramAudioSpan, ...],
    kind: ProgramContentKind,
) -> None:
    segment = ProgramSegment(BASE_RANGE, kind, layers, contributions)
    assert segment.content_kind is kind
    assert segment.video_layers == layers


def test_segment_rejects_content_kind_that_does_not_match_contributions() -> None:
    with pytest.raises(ValueError, match="content_kind"):
        ProgramSegment(
            BASE_RANGE,
            ProgramContentKind.VIDEO_ONLY,
            (),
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
        video_layers=(),
        audio_contributions=(contribution,),
    )
    gap = ProgramInstantSemantics(
        header=header,
        at=Time.zero(),
        state=ProgramTimeState.GAP,
        content_kind=ProgramContentKind.GAP,
        video_layers=(),
        audio_contributions=(),
    )
    assert content.audio_contributions == (contribution,)
    assert gap.audio_contributions == ()


def test_instant_video_layers_are_ordered_and_content_kind_derived() -> None:
    header = _header()
    layer = _instant_video()
    content = ProgramInstantSemantics(
        header=header,
        at=Time.zero(),
        state=ProgramTimeState.CONTENT,
        content_kind=ProgramContentKind.VIDEO_ONLY,
        video_layers=(layer,),
        audio_contributions=(),
    )
    assert content.video_layers == (layer,)
    assert not hasattr(content, "video")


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


def test_clip_transform_capability_requires_source_and_value() -> None:
    requirement = ProgramCapabilityRequirement(
        kind=ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM,
        source=VIDEO_SOURCE,
        transform=ClipTransform(),
    )
    assert requirement.transform == ClipTransform()
    with pytest.raises(ValueError, match="requires transform"):
        ProgramCapabilityRequirement(
            kind=ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM,
            source=VIDEO_SOURCE,
        )
    with pytest.raises(ValueError, match="forbids populated fields"):
        ProgramCapabilityRequirement(
            kind=ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM,
            source=VIDEO_SOURCE,
            transform=ClipTransform(),
            conform=ConformPolicy.NONE,
        )


def test_layer_composite_capability_is_parameter_free() -> None:
    requirement = ProgramCapabilityRequirement(
        kind=ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE,
    )
    assert requirement.source is None
    assert requirement.transform is None
    with pytest.raises(ValueError, match="forbids populated fields"):
        ProgramCapabilityRequirement(
            kind=ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE,
            transform=ClipTransform(),
        )
    assert not hasattr(ProgramCapabilityKind, "VIDEO_CANVAS_FIT")
