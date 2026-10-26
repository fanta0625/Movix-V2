"""Focused Core tests for Clip-owned static compositing (Contract §3).

Owner: ``movix.core``. Covers the ``ClipTransform`` / ``ClipCompositing`` value
rules, the bidirectional ``Clip.compositing`` existence rule, and the explicit
propagation of the field through every Core rebuild path (split, trim, detach,
placement, TimelineEditor move/shift).
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    CLIP_TRANSFORM_POSITION_LIMIT,
    CLIP_TRANSFORM_SCALE_MAX,
    CLIP_TRANSFORM_SCALE_MIN,
    Clip,
    ClipBlendMode,
    ClipCompositing,
    ClipTransform,
    ConformPolicy,
    CoreError,
    ElementKind,
    ErrorCode,
    Time,
    TimeRange,
    create_project_semantic_snapshot,
)
from movix.core._clip import AudioElement, VideoElement
from movix.core._clip_edit import split_clip, trim_clip_start
from movix.core._detach import detach_clip_elements
from movix.core._placement import PlacementComponent, assemble_clip
from tests.core.support import make_scenario


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _video(
    element_id: str = "element-v",
    *,
    stream_id: str = "stream-v",
    clip_start: str | int | Fraction = 0,
    clip_duration: str | int | Fraction = 4,
) -> VideoElement:
    return VideoElement(
        element_id,
        "asset-1",
        stream_id,
        TimeRange(_seconds(0), _seconds(clip_duration)),
        TimeRange(_seconds(clip_start), _seconds(clip_duration)),
        ConformPolicy.NONE,
    )


def _audio(
    element_id: str = "element-a",
    *,
    clip_start: str | int | Fraction = 0,
    clip_duration: str | int | Fraction = 4,
) -> AudioElement:
    return AudioElement(
        element_id,
        "asset-1",
        "stream-a",
        TimeRange(_seconds(0), _seconds(clip_duration)),
        TimeRange(_seconds(clip_start), _seconds(clip_duration)),
        ConformPolicy.NONE,
    )


def _compositing() -> ClipCompositing:
    return ClipCompositing(
        transform=ClipTransform(
            position_x=Fraction(-3, 2),
            position_y=Fraction(5, 4),
            scale=Fraction(3, 2),
            rotation_degrees_cw=Fraction(45, 2),
        ),
        opacity=Fraction(1, 3),
    )


def _clip(*elements: object, compositing: ClipCompositing | None = None) -> Clip:
    resolved = tuple(elements)  # type: ignore[arg-type]
    return Clip(
        "clip-a",
        "Shot",
        TimeRange(_seconds(100), _seconds(4)),
        resolved,
        primary_element_id=resolved[0].id,  # type: ignore[attr-defined]
        compositing=compositing,
    )


# --------------------------------------------------------------------------
# Value objects
# --------------------------------------------------------------------------


def test_default_transform_is_identity() -> None:
    transform = ClipTransform()

    assert transform.position_x == 0
    assert transform.position_y == 0
    assert transform.scale == 1
    assert transform.rotation_degrees_cw == 0
    assert ClipCompositing() == ClipCompositing(
        transform=ClipTransform(), opacity=Fraction(1)
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    (
        (Fraction(0), Fraction(0)),
        (Fraction(90), Fraction(90)),
        (Fraction(360), Fraction(0)),
        (Fraction(450), Fraction(90)),
        (Fraction(-90), Fraction(270)),
        (Fraction(-450), Fraction(270)),
        (Fraction(1, 3), Fraction(1, 3)),
    ),
)
def test_rotation_is_normalized_into_canonical_range(
    raw: Fraction, expected: Fraction
) -> None:
    assert ClipTransform(rotation_degrees_cw=raw).rotation_degrees_cw == expected


@pytest.mark.parametrize(
    "kwargs",
    (
        {"position_x": 1.5},
        {"position_y": Fraction(100_001)},
        {"position_x": -CLIP_TRANSFORM_POSITION_LIMIT - 1},
        {"scale": Fraction(0)},
        {"scale": Fraction(1, 101)},
        {"scale": Fraction(101)},
        {"scale": True},
        {"rotation_degrees_cw": "90"},
        {"mirror_horizontal": 1},
        {"mirror_horizontal": "yes"},
        {"mirror_horizontal": None},
    ),
)
def test_invalid_transform_values_are_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(CoreError) as error:
        ClipTransform(**kwargs)  # type: ignore[arg-type]

    assert error.value.code is ErrorCode.INVALID_CLIP
    assert error.value.details["reason"] == "invalid_clip_transform"


def test_horizontal_mirror_is_a_closed_boolean_switch() -> None:
    """Mirror is an explicit flag, never a negative scale or a float."""

    mirrored = ClipTransform(mirror_horizontal=True)

    assert mirrored.mirror_horizontal is True
    assert mirrored.scale == 1
    assert ClipTransform() == ClipTransform(mirror_horizontal=False)
    # It is part of the evaluated Transform value, so every consumer that
    # already carries the Transform carries the mirror unchanged.
    assert ClipCompositing(transform=mirrored).transform is mirrored


def test_min_and_max_scale_and_position_are_accepted() -> None:
    accepted = ClipTransform(
        position_x=CLIP_TRANSFORM_POSITION_LIMIT,
        position_y=-CLIP_TRANSFORM_POSITION_LIMIT,
        scale=CLIP_TRANSFORM_SCALE_MIN,
    )
    assert accepted.scale == CLIP_TRANSFORM_SCALE_MIN
    assert ClipTransform(scale=CLIP_TRANSFORM_SCALE_MAX).scale == (
        CLIP_TRANSFORM_SCALE_MAX
    )


@pytest.mark.parametrize(
    "kwargs",
    (
        {"opacity": -1},
        {"opacity": Fraction(3, 2)},
        {"opacity": 0.5},
        {"opacity": True},
        {"transform": "identity"},
        {"blend_mode": "color_dodge"},
    ),
)
def test_invalid_compositing_values_are_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(CoreError) as error:
        ClipCompositing(**kwargs)  # type: ignore[arg-type]

    assert error.value.code is ErrorCode.INVALID_CLIP
    assert error.value.details["reason"] == "invalid_clip_compositing"


def test_blend_mode_is_a_closed_four_token_set() -> None:
    assert {mode.value for mode in ClipBlendMode} == {
        "normal",
        "multiply",
        "screen",
        "overlay",
    }
    assert ClipCompositing().blend_mode is ClipBlendMode.NORMAL
    for mode in ClipBlendMode:
        assert ClipCompositing(blend_mode=mode).blend_mode is mode


# --------------------------------------------------------------------------
# Clip bidirectional existence rule
# --------------------------------------------------------------------------


def test_video_clip_requires_compositing() -> None:
    with pytest.raises(CoreError) as error:
        _clip(_video())

    assert error.value.code is ErrorCode.INVALID_CLIP
    assert error.value.details["reason"] == "invalid_clip_compositing"


def test_non_video_clip_must_not_carry_compositing() -> None:
    with pytest.raises(CoreError) as error:
        _clip(_audio(), compositing=ClipCompositing())

    assert error.value.code is ErrorCode.INVALID_CLIP
    assert error.value.details["reason"] == "invalid_clip_compositing"


def test_clip_without_video_accepts_none_and_video_accepts_value() -> None:
    audio_only = _clip(_audio())
    video = _clip(_video(), _audio(), compositing=_compositing())

    assert audio_only.compositing is None
    assert video.compositing == _compositing()


# --------------------------------------------------------------------------
# Propagation through rebuild paths
# --------------------------------------------------------------------------


def test_split_copies_compositing_to_each_video_side() -> None:
    source = _clip(_video(), _audio(), compositing=_compositing())

    left, right = split_clip(
        source,
        _seconds(102),
        new_clip_id="clip-b",
        new_element_ids=("element-v-right", "element-a-right"),
    )

    assert left.compositing == _compositing()
    assert right.compositing == _compositing()


def test_trim_that_removes_the_video_element_drops_compositing() -> None:
    source = _clip(
        _video(clip_start=0, clip_duration=2),
        _audio(clip_start=2, clip_duration=2),
        compositing=_compositing(),
    )

    trimmed = trim_clip_start(source, _seconds(102))

    assert trimmed.video_elements == ()
    assert trimmed.compositing is None


def test_partial_detach_keeps_compositing_on_the_video_result_only() -> None:
    source = _clip(_video(), _audio(), compositing=_compositing())

    result = detach_clip_elements(source, ["element-a"], new_clip_ids=["clip-b"])

    assert result.remaining is not None
    assert result.remaining.compositing == _compositing()
    assert result.detached[0].compositing is None


def test_full_detach_assigns_compositing_per_result() -> None:
    source = _clip(_video(), _audio(), compositing=_compositing())

    result = detach_clip_elements(source, new_clip_ids=["clip-b"])

    by_video = {
        clip.video_elements != (): clip.compositing for clip in result.detached
    }
    assert by_video[True] == _compositing()
    assert by_video[False] is None


def test_placement_defaults_compositing_for_video_and_none_for_audio() -> None:
    video_placement = assemble_clip(
        clip_id="clip-v",
        name="V",
        at=_seconds(0),
        components=(
            PlacementComponent(
                "element-v",
                "asset-1",
                "stream-v",
                ElementKind.VIDEO,
                TimeRange(_seconds(0), _seconds(4)),
                stream_duration=_seconds(20),
            ),
        ),
    )
    audio_placement = assemble_clip(
        clip_id="clip-a",
        name="A",
        at=_seconds(0),
        components=(
            PlacementComponent(
                "element-a",
                "asset-1",
                "stream-a",
                ElementKind.AUDIO,
                TimeRange(_seconds(0), _seconds(4)),
                stream_duration=_seconds(20),
            ),
        ),
    )

    assert video_placement.compositing == ClipCompositing()
    assert audio_placement.compositing is None


def test_semantic_snapshot_includes_every_compositing_field() -> None:
    def snapshot(compositing: ClipCompositing) -> str:
        scenario = make_scenario()
        clip = _clip(
            _video(stream_id="video-0"), compositing=compositing
        )
        scenario.editor.insert_clip(scenario.video_track.id, clip)
        return create_project_semantic_snapshot(scenario.project).sha256

    baseline = snapshot(ClipCompositing())
    changed_opacity = snapshot(ClipCompositing(opacity=Fraction(1, 2)))
    changed_transform = snapshot(
        ClipCompositing(transform=ClipTransform(position_x=Fraction(1)))
    )

    assert len({baseline, changed_opacity, changed_transform}) == 3


def test_timeline_editor_move_and_shift_preserve_compositing() -> None:
    scenario = make_scenario()
    source = _clip(
        _video(stream_id="video-0"), compositing=_compositing()
    )
    scenario.editor.insert_clip(scenario.video_track.id, source)

    moved = scenario.editor.move_clip(
        source.id,
        target_track_id=scenario.video_track.id,
        at=_seconds(120),
    )
    shifted = scenario.editor.shift_clip(source.id, Time.seconds(1))

    assert moved.compositing == _compositing()
    assert shifted.compositing == _compositing()
