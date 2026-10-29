"""Core animation resource and animation sticker coverage (TGC-UC-003)."""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    ANIMATION_FORMAT_LOTTIE_JSON,
    AnimationPlayback,
    AnimationResource,
    AnimationStickerObject,
    CoreError,
    ErrorCode,
    FrameRate,
    GraphicsFade,
    GraphicsKind,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    animation_source_frame,
)
from movix.core._media_locator_codec import ProjectDocumentContext
from movix.core._media_target import MediaPathFlavor
from movix.core._project_codec import (
    PROJECT_JSON_V17_SCHEMA,
    project_from_dict,
    project_to_dict,
)
from movix.core._timeline import Timeline
from tests.core.support import local_media_target

_EDIT_RATE = FrameRate(25)
_SOURCE_RATE = FrameRate(30)
_SHA = "a" * 64
_CONTEXT = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _project() -> Project:
    return Project.create(
        name="Stickers",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )


def _resource(**overrides: object) -> AnimationResource:
    values: dict[str, object] = {
        "id": "animation-1",
        "name": "Confetti",
        "semantic_media_target": local_media_target("media/confetti.json"),
        "content_sha256": _SHA,
        "width": 64,
        "height": 64,
        "frame_count": 60,
        "frame_rate": _SOURCE_RATE,
    }
    values.update(overrides)
    return AnimationResource(**values)  # type: ignore[arg-type]


def _sticker(**overrides: object) -> AnimationStickerObject:
    values: dict[str, object] = {
        "id": "sticker-1",
        "timeline_range": TimeRange(_seconds(1), _seconds(2)),
        "fade": GraphicsFade(),
        "resource_id": "animation-1",
        "playback": AnimationPlayback(),
        "x_fraction": Fraction(1, 10),
        "y_fraction": Fraction(1, 10),
        "width_fraction": Fraction(1, 4),
        "opacity": Fraction(1),
    }
    values.update(overrides)
    return AnimationStickerObject(**values)  # type: ignore[arg-type]


def test_resource_defaults_and_closed_format() -> None:
    resource = _resource()
    assert resource.format == ANIMATION_FORMAT_LOTTIE_JSON
    assert resource.frame_count == 60
    assert resource.frame_rate == _SOURCE_RATE
    with pytest.raises(CoreError) as error:
        _resource(format="lottie_zip")
    assert error.value.code is ErrorCode.INVALID_ANIMATION


@pytest.mark.parametrize(
    "overrides",
    [
        {"content_sha256": "A" * 64},
        {"content_sha256": "a" * 63},
        {"width": 0},
        {"height": 4097},
        {"frame_count": 0},
        {"frame_count": 100_001},
        {"frame_rate": FrameRate(121)},
        {"name": "   "},
        {"name": "x" * 121},
    ],
)
def test_resource_rejects_invalid_metadata(overrides: dict[str, object]) -> None:
    with pytest.raises(CoreError) as error:
        _resource(**overrides)
    assert error.value.code in (
        ErrorCode.INVALID_ANIMATION,
        ErrorCode.INVALID_ID,
    )


@pytest.mark.parametrize(
    "speed",
    [Fraction(1, 9), Fraction(9), Fraction(0)],
)
def test_playback_rejects_speed_outside_closed_domain(speed: Fraction) -> None:
    with pytest.raises(CoreError):
        AnimationPlayback(speed=speed)


def test_playback_accepts_closed_speed_bounds() -> None:
    assert AnimationPlayback(speed=Fraction(1, 8)).speed == Fraction(1, 8)
    assert AnimationPlayback(speed=Fraction(8)).speed == Fraction(8)


def test_sticker_kind_and_graphics_rules() -> None:
    sticker = _sticker()
    assert sticker.kind is GraphicsKind.ANIMATION_STICKER
    assert sticker.text_blocks == ()
    with pytest.raises(CoreError) as error:
        _sticker(width_fraction=Fraction(0))
    assert error.value.code is ErrorCode.INVALID_ANIMATION
    with pytest.raises(CoreError):
        _sticker(fade=GraphicsFade(_seconds(2), _seconds(2)))


def _map(
    *,
    playback: AnimationPlayback,
    at: str | Fraction,
    frame_count: int = 60,
    frame_rate: FrameRate = _SOURCE_RATE,
    timeline_range: TimeRange | None = None,
) -> int | None:
    return animation_source_frame(
        frame_count=frame_count,
        frame_rate=frame_rate,
        playback=playback,
        timeline_range=timeline_range
        or TimeRange(_seconds(1), _seconds(10)),
        at=_seconds(at),
    )


def test_source_frame_linear_mapping_and_floor() -> None:
    playback = AnimationPlayback(speed=Fraction(1), loop=True)
    assert _map(playback=playback, at=1) == 0
    assert _map(playback=playback, at=1 + Fraction(1, 30)) == 1
    assert _map(playback=playback, at=1 + Fraction(1, 60)) == 0


def test_source_frame_speed_multiplies_exact_rate() -> None:
    playback = AnimationPlayback(speed=Fraction(2), loop=True)
    assert _map(playback=playback, at=2) == 60 % 60
    assert _map(playback=playback, at=1 + Fraction(1, 4)) == 15
    slow = AnimationPlayback(speed=Fraction(1, 2), loop=False)
    assert _map(playback=slow, at=1 + Fraction(1, 2) * 2) == 15
    assert _map(playback=slow, at=3) == 30


def test_source_frame_loops_and_clamps() -> None:
    loop = AnimationPlayback(loop=True)
    assert _map(playback=loop, at=3) == 0
    assert _map(playback=loop, at=1 + Fraction(3, 2)) == 45
    hold = AnimationPlayback(loop=False)
    assert _map(playback=hold, at=10) == 59
    assert _map(playback=hold, at=5) == 59


def test_source_frame_uses_fractional_resource_rate_exactly() -> None:
    playback = AnimationPlayback()
    rate = FrameRate(2997, 100)
    mapped = _map(
        playback=playback,
        at=3,
        frame_count=10_000,
        frame_rate=rate,
    )
    assert mapped == 59


def test_source_frame_returns_none_outside_object_range() -> None:
    playback = AnimationPlayback()
    assert _map(playback=playback, at=Fraction(1, 2)) is None
    assert (
        animation_source_frame(
            frame_count=60,
            frame_rate=_SOURCE_RATE,
            playback=playback,
            timeline_range=TimeRange(_seconds(1), _seconds(1)),
            at=_seconds(2),
        )
        is None
    )


def test_project_validates_resource_reference() -> None:
    project = _project()
    project.add_animation_resource(_resource())
    project._replace_timeline(
        Timeline(
            "timeline-1",
            "Main",
            (
                # A Graphics Track is created through the editing surface in
                # production; here the aggregate validation of an unknown
                # resource is exercised through the public add/replace path.
            ),
        )
    )
    assert project.get_animation_resource("animation-1").frame_count == 60
    with pytest.raises(CoreError) as missing:
        project.get_animation_resource("animation-2")
    assert missing.value.code is ErrorCode.ENTITY_NOT_FOUND
    with pytest.raises(CoreError) as duplicate:
        project.add_animation_resource(_resource())
    assert duplicate.value.code is ErrorCode.DUPLICATE_ID


def test_codec_round_trip_with_sticker() -> None:
    project = _project()
    project.add_animation_resource(_resource())
    timeline = project.timeline
    from movix.core._graphics import GraphicsTrack
    from movix.core._timeline import Track
    from movix.core.enums import TrackKind

    track = Track(
        "track-graphics",
        "Stickers",
        TrackKind.GRAPHICS,
        graphics=GraphicsTrack((_sticker(),)),
    )
    project._replace_timeline(Timeline(timeline.id, timeline.name, (track,)))

    document = project_to_dict(project, target_context=_CONTEXT)
    assert document["schema"] == PROJECT_JSON_V17_SCHEMA
    assert document["animation_resources"][0]["content_sha256"] == _SHA
    restored = project_from_dict(document, source_context=_CONTEXT)
    restored_sticker = restored.timeline.tracks[0].graphics_objects[0]
    assert isinstance(restored_sticker, AnimationStickerObject)
    assert restored_sticker.playback == AnimationPlayback()
    assert restored_sticker.resource_id == "animation-1"
    assert (
        restored.animation_resources[0].semantic_media_target
        == project.animation_resources[0].semantic_media_target
    )


def test_codec_rejects_sticker_with_unknown_resource() -> None:
    project = _project()
    timeline = project.timeline
    from movix.core._graphics import GraphicsTrack
    from movix.core._timeline import Track
    from movix.core.enums import TrackKind

    track = Track(
        "track-graphics",
        "Stickers",
        TrackKind.GRAPHICS,
        graphics=GraphicsTrack((_sticker(),)),
    )
    with pytest.raises(CoreError) as error:
        project._replace_timeline(
            Timeline(timeline.id, timeline.name, (track,))
        )
    assert error.value.code is ErrorCode.ENTITY_NOT_FOUND
