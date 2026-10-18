"""Core Clip effect-stack and static-mask ownership / codec behavior."""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    BlurEffectParams,
    Clip,
    ClipEffect,
    ClipEffectKind,
    ClipCompositing,
    ClipTransform,
    ConformPolicy,
    CoreError,
    CropEffectParams,
    EffectMask,
    EffectMaskShape,
    ErrorCode,
    SharpenEffectParams,
    Time,
    TimeRange,
    default_effect_params,
)
from movix.core._clip_codec import clip_document, parse_clip
from movix.core._clip_edit import split_clip
from movix.core._detach import detach_clip_elements
from movix.core._project_document_fields import ProjectFormatError
from movix.core._project_snapshot import create_project_semantic_snapshot
from movix.core._clip import VideoElement, AudioElement
from tests.editing.test_clip_compositing_edit import _project


def _video(identifier: str = "video-1", duration: int = 2) -> VideoElement:
    return VideoElement(
        identifier,
        "asset-1",
        "video-0",
        TimeRange(Time.seconds(3), Time.seconds(duration)),
        TimeRange(Time.zero(), Time.seconds(duration)),
        ConformPolicy.NONE,
    )


def _audio(identifier: str = "audio-1", duration: int = 2) -> AudioElement:
    return AudioElement(
        identifier,
        "asset-1",
        "audio-0",
        TimeRange(Time.seconds(3), Time.seconds(duration)),
        TimeRange(Time.zero(), Time.seconds(duration)),
    )


def _clip(*effects: ClipEffect, elements=None) -> Clip:
    values = elements if elements is not None else (_video(),)
    return Clip(
        "clip-1",
        "Clip",
        TimeRange(Time.zero(), Time.seconds(2)),
        values,
        primary_element_id=values[0].id,
        compositing=(
            ClipCompositing() if any(isinstance(value, VideoElement) for value in values) else None
        ),
        effects=effects,
    )


def _blur(effect_id: str = "effect-blur", mask: EffectMask | None = None) -> ClipEffect:
    return ClipEffect(
        effect_id,
        ClipEffectKind.BLUR,
        BlurEffectParams(Fraction(4)),
        mask=mask,
    )


def test_defaults_and_closed_kinds() -> None:
    assert ClipEffect.default("e1", ClipEffectKind.CROP).params == CropEffectParams()
    assert default_effect_params(ClipEffectKind.BLUR) == BlurEffectParams(Fraction(8))
    assert default_effect_params(ClipEffectKind.SHARPEN) == SharpenEffectParams(
        Fraction(1, 2)
    )
    with pytest.raises(CoreError) as error:
        ClipEffect.default("e1", "blur")  # type: ignore[arg-type]
    assert error.value.code is ErrorCode.INVALID_CLIP


@pytest.mark.parametrize(
    "kind, build",
    (
        (ClipEffectKind.CROP, lambda: CropEffectParams(left=Fraction(-1, 2))),
        (ClipEffectKind.CROP, lambda: CropEffectParams(
            left=Fraction(3, 4), right=Fraction(1, 2),
        )),
        (ClipEffectKind.CROP, lambda: CropEffectParams(
            top=Fraction(3, 4), bottom=Fraction(1, 2),
        )),
        (ClipEffectKind.BLUR, lambda: BlurEffectParams(Fraction(-1))),
        (ClipEffectKind.BLUR, lambda: BlurEffectParams(Fraction(201))),
        (ClipEffectKind.SHARPEN, lambda: SharpenEffectParams(Fraction(-1, 2))),
        (ClipEffectKind.SHARPEN, lambda: SharpenEffectParams(Fraction(3, 2))),
    ),
)
def test_parameter_ranges_are_rejected_before_persistence(kind, build) -> None:
    with pytest.raises(CoreError) as error:
        build()
    assert error.value.code is ErrorCode.INVALID_CLIP


def test_mask_rules() -> None:
    with pytest.raises(CoreError):
        EffectMask(width=Fraction(0))
    with pytest.raises(CoreError):
        EffectMask(center_x=Fraction(3, 2))
    with pytest.raises(CoreError):
        EffectMask(feather=Fraction(3, 2))
    with pytest.raises(CoreError) as error:
        ClipEffect(
            "e1",
            ClipEffectKind.CROP,
            CropEffectParams(),
            mask=EffectMask(),
        )
    assert error.value.code is ErrorCode.INVALID_CLIP
    assert _blur(mask=EffectMask()).mask is not None


def test_clip_ownership_rules() -> None:
    clip = _clip(_blur())
    assert clip.has_effect("effect-blur")
    assert clip.effect("effect-blur") == _blur()
    with pytest.raises(CoreError) as error:
        Clip(
            "clip-audio",
            "Audio",
            TimeRange(Time.zero(), Time.seconds(2)),
            (_audio(),),
            primary_element_id="audio-1",
            effects=(_blur(),),
        )
    assert error.value.code is ErrorCode.INVALID_CLIP
    with pytest.raises(CoreError) as duplicate:
        _clip(_blur(), _blur())
    assert duplicate.value.code is ErrorCode.DUPLICATE_ID


def test_codec_round_trip_preserves_order_identity_and_masks() -> None:
    mask = EffectMask(
        EffectMaskShape.ELLIPSE,
        center_x=Fraction(1, 4),
        center_y=Fraction(3, 4),
        width=Fraction(1, 2),
        height=Fraction(1, 3),
        feather=Fraction(1, 5),
        invert=True,
    )
    clip = _clip(
        ClipEffect("effect-crop", ClipEffectKind.CROP, CropEffectParams(
            left=Fraction(1, 10), top=Fraction(1, 5),
        )),
        _blur("effect-blur", mask),
        ClipEffect(
            "effect-sharpen",
            ClipEffectKind.SHARPEN,
            SharpenEffectParams(Fraction(1, 4)),
            enabled=False,
        ),
    )
    document = clip_document(clip)
    assert [item["id"] for item in document["effects"]] == [
        "effect-crop",
        "effect-blur",
        "effect-sharpen",
    ]
    assert parse_clip(document, "clip") == clip


def test_codec_rejects_unknown_kind_and_invalid_values() -> None:
    document = clip_document(_clip(_blur()))
    document["effects"][0]["kind"] = "glow"
    with pytest.raises(ProjectFormatError):
        parse_clip(document, "clip")
    document = clip_document(_clip(_blur()))
    document["effects"][0]["mask"] = {
        "shape": "rectangle",
        "center_x": {"numerator": 3, "denominator": 2},
        "center_y": {"numerator": 1, "denominator": 2},
        "width": {"numerator": 1, "denominator": 2},
        "height": {"numerator": 1, "denominator": 2},
        "feather": {"numerator": 0, "denominator": 1},
        "invert": False,
    }
    with pytest.raises(ProjectFormatError):
        parse_clip(document, "clip")


def test_codec_rejects_effect_stack_without_video_element() -> None:
    clip = _clip(elements=(_audio(),))
    document = clip_document(clip)
    document["effects"] = []
    with pytest.raises(ProjectFormatError):
        parse_clip(document, "clip")


def test_split_copies_effects_with_independent_identity() -> None:
    clip = _clip(_blur(mask=EffectMask()))
    left, right = split_clip(
        clip,
        Time.seconds(1),
        new_clip_id="clip-right",
        new_element_ids=("video-right",),
    )
    assert left.effects == clip.effects
    assert right.effects[0].id != clip.effects[0].id
    assert right.effects[0].mask == clip.effects[0].mask
    assert right.effects[0].params == clip.effects[0].params


def test_detach_copies_effects_only_on_video_results() -> None:
    clip = _clip(_blur(), elements=(_video(), _audio()))
    result = detach_clip_elements(
        clip,
        ("audio-1",),
        new_clip_ids=("clip-audio",),
    )
    assert result.remaining is not None
    assert result.remaining.effects == clip.effects
    detached = result.detached[0]
    assert detached.effects == ()


def test_semantic_snapshot_tracks_effect_parameters() -> None:
    project = _project()
    editor = project.edit_timeline(project.timeline.id)
    clip = project.timeline.get_clip("clip-v1")
    track = project.timeline.find_track_for_clip("clip-v1")
    editor._replace_item(track, _with_effects(clip, _blur("effect-1")))
    baseline = create_project_semantic_snapshot(project)
    editor._replace_item(
        track,
        _with_effects(
            project.timeline.get_clip("clip-v1"),
            _blur("effect-1").with_params(BlurEffectParams(Fraction(9))),
        ),
    )
    assert create_project_semantic_snapshot(project).sha256 != baseline.sha256


def _with_effects(clip, *effects):
    return Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=effects,
    )

def test_trim_and_slip_keep_the_stack_values() -> None:
    from movix.core._clip_edit import slip_clip, trim_clip_end, trim_clip_start

    clip = _clip(_blur(mask=EffectMask()))
    shorter = trim_clip_end(clip, Time.seconds(1))
    assert shorter.effects == clip.effects
    later = trim_clip_start(clip, Time.seconds(1))
    assert later.effects == clip.effects
    slipped = slip_clip(clip, Time.seconds(1))
    assert slipped.effects == clip.effects


def test_overwrite_residues_copy_effects_on_both_video_sides() -> None:
    from movix.core._clip_edit import split_clip_residues

    clip = _clip(_blur())
    left, right = split_clip_residues(
        clip,
        left_end=Time.seconds(1),
        right_start=Time.seconds(1),
        new_clip_id="clip-right",
        new_element_ids=("video-right",),
    )
    assert left is not None and right is not None
    assert left.effects == clip.effects
    assert right.effects[0].id != clip.effects[0].id
    assert right.effects[0].params == clip.effects[0].params

def test_codec_rejects_out_of_range_crop_params() -> None:
    document = clip_document(_clip(_blur()))
    document["effects"][0] = {
        "id": "effect-crop",
        "kind": "crop",
        "params": {
            "left": {"numerator": 3, "denominator": 2},
            "top": {"numerator": 0, "denominator": 1},
            "right": {"numerator": 0, "denominator": 1},
            "bottom": {"numerator": 0, "denominator": 1},
        },
        "enabled": True,
    }
    with pytest.raises(ProjectFormatError):
        parse_clip(document, "clip")
