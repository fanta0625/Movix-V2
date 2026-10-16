"""Focused tests for the composite Clip / Element production foundation.

These tests own the *settled* invariants of
``movix.core._clip`` (``OPEN-087``): value object validation, single
ownership, ``primary``, precise local/source mapping and the element level
alignment rules. They deliberately do not assert anything about the still open
multi-video decision (Core §15.11 P1).
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from fractions import Fraction

import pytest

from movix.core import (
    Asset,
    AudioStream,
    ConformPolicy,
    CoreError,
    ErrorCode,
    FrameRate,
    Time,
    TimeRange,
    VideoStream,
)
from movix.core._clip import (
    AudioElement,
    Clip,
    ClipCompositing,
    SubtitleElement,
    VideoElement,
    absolute_element_range,
    validate_clip_media_bindings,
)
from tests.core.support import local_media_target

_EDIT_RATE = FrameRate(25)


def _asset(
    *,
    asset_id: str = "asset-1",
    video_rate: FrameRate | None = FrameRate(25),
    video_duration: Time | None = Time.seconds(60),
    audio_duration: Time | None = Time.seconds(60),
) -> Asset:
    return Asset(
        asset_id,
        "Camera",
        local_media_target("media/camera.mov"),
        (
            VideoStream("stream-v", video_duration, frame_rate=video_rate),
            AudioStream("stream-a", audio_duration, 48000),
        ),
        confirmed_stream_ids=("stream-v", "stream-a"),
    )


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _video(
    *,
    element_id: str = "element-v",
    clip_start: str | int | Fraction = 0,
    clip_duration: str | int | Fraction = 10,
    source_start: str | int | Fraction = 20,
    source_duration: str | int | Fraction | None = None,
    stream_id: str = "stream-v",
    asset_id: str = "asset-1",
    conform: ConformPolicy = ConformPolicy.NONE,
) -> VideoElement:
    duration = _seconds(clip_duration if source_duration is None else source_duration)
    return VideoElement(
        element_id,
        asset_id,
        stream_id,
        TimeRange(_seconds(source_start), duration),
        TimeRange(_seconds(clip_start), _seconds(clip_duration)),
        conform,
    )


def _audio(
    *,
    element_id: str = "element-a",
    clip_start: str | int | Fraction = 0,
    clip_duration: str | int | Fraction = 10,
    source_start: str | int | Fraction = 5,
    muted: bool = False,
) -> AudioElement:
    return AudioElement(
        element_id,
        "asset-1",
        "stream-a",
        TimeRange(_seconds(source_start), _seconds(clip_duration)),
        TimeRange(_seconds(clip_start), _seconds(clip_duration)),
        ConformPolicy.NONE,
        muted=muted,
    )


def _subtitle(
    *,
    element_id: str = "element-s",
    clip_start: str | int | Fraction = 1,
    clip_duration: str | int | Fraction = 3,
    text: str = "Hello",
) -> SubtitleElement:
    return SubtitleElement(
        element_id,
        text,
        TimeRange(_seconds(clip_start), _seconds(clip_duration)),
    )


def _clip(
    *elements: object,
    clip_id: str = "clip-a",
    primary: str = "element-v",
    start: str | int | Fraction = 100,
    duration: str | int | Fraction = 10,
) -> Clip:
    resolved = tuple(elements)  # type: ignore[arg-type]
    return Clip(
        clip_id,
        "Shot 01",
        TimeRange(_seconds(start), _seconds(duration)),
        resolved,
        primary_element_id=primary,
        compositing=(
            ClipCompositing()
            if any(isinstance(item, VideoElement) for item in resolved)
            else None
        ),
    )


def _validate(clip: Clip, *, assets: dict[str, Asset] | None = None) -> None:
    validate_clip_media_bindings(
        clip,
        timeline_id="timeline-1",
        edit_rate=_EDIT_RATE,
        assets=assets if assets is not None else {"asset-1": _asset()},
    )


# --------------------------------------------------------------------------
# Structure
# --------------------------------------------------------------------------


def test_clip_keeps_stable_element_order_and_primary() -> None:
    video = _video()
    audio = _audio()
    subtitle = _subtitle()

    clip = _clip(video, audio, subtitle)

    assert clip.elements == (video, audio, subtitle)
    assert clip.primary_element_id == "element-v"
    assert clip.primary_element is video
    assert clip.video_elements == (video,)
    assert clip.audio_elements == (audio,)
    assert clip.subtitle_elements == (subtitle,)
    assert clip.has_visual_elements is True
    assert clip.is_subtitle_only is False


def test_subtitle_only_clip_reports_subtitle_track_kind() -> None:
    subtitle = _subtitle()
    clip = _clip(subtitle, primary="element-s")

    assert clip.is_subtitle_only is True
    assert clip.has_visual_elements is False


def test_audio_only_clip_is_media_not_subtitle() -> None:
    clip = _clip(_audio(), primary="element-a")

    assert clip.is_subtitle_only is False
    assert clip.has_visual_elements is False


def test_absolute_element_range_offsets_delayed_audio() -> None:
    clip = _clip(_video(), _audio(clip_start=Fraction(1, 2), clip_duration=9))
    audio = clip.audio_elements[0]

    absolute = absolute_element_range(clip, audio)

    assert absolute.start == _seconds(Fraction(201, 2))
    assert absolute.end == _seconds(Fraction(219, 2))
    assert absolute.duration == _seconds(9)


def test_clip_and_elements_are_immutable() -> None:
    clip = _clip(_video(), _audio())

    with pytest.raises(FrozenInstanceError):
        clip.name = "other"  # type: ignore[misc]


def test_element_lookup_rejects_unknown_element() -> None:
    clip = _clip(_video())

    assert clip.has_element("element-v") is True
    assert clip.has_element("element-x") is False
    with pytest.raises(CoreError) as error:
        clip.element("element-x")

    assert error.value.code is ErrorCode.ENTITY_NOT_FOUND


def test_absolute_range_of_rejects_foreign_element() -> None:
    clip = _clip(_video())
    foreign = _audio()

    with pytest.raises(CoreError) as error:
        clip.absolute_range_of(foreign)

    assert error.value.code is ErrorCode.ENTITY_NOT_FOUND


# --------------------------------------------------------------------------
# Clip invariants
# --------------------------------------------------------------------------


def test_empty_elements_are_rejected() -> None:
    with pytest.raises(CoreError) as error:
        _clip(primary="element-v")

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_primary_must_resolve_inside_the_clip() -> None:
    with pytest.raises(CoreError) as error:
        _clip(_video(), primary="element-other")

    assert error.value.code is ErrorCode.INVALID_CLIP
    assert error.value.path == "primary_element_id"


def test_duplicate_element_ids_are_rejected() -> None:
    with pytest.raises(CoreError) as error:
        _clip(_video(element_id="element-x"), _audio(element_id="element-x"))

    assert error.value.code is ErrorCode.DUPLICATE_ID


def test_element_id_may_not_collide_with_its_clip_id() -> None:
    with pytest.raises(CoreError) as error:
        _clip(_video(element_id="clip-a"), clip_id="clip-a")

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_clip_range_must_stay_inside_the_container() -> None:
    with pytest.raises(CoreError) as error:
        _clip(
            _video(clip_start=5, clip_duration=8),
            duration=10,
            primary="element-v",
        )

    assert error.value.code is ErrorCode.INVALID_TIME_RANGE


def test_clip_range_end_equal_to_container_duration_is_legal() -> None:
    clip = _clip(_video(clip_start=0, clip_duration=10), duration=10)

    assert clip.elements[0].clip_range.end == _seconds(10)


def test_source_and_clip_durations_must_match() -> None:
    with pytest.raises(CoreError) as error:
        VideoElement(
            "element-v",
            "asset-1",
            "stream-v",
            TimeRange(_seconds(20), _seconds(9)),
            TimeRange(_seconds(0), _seconds(10)),
        )

    assert error.value.code is ErrorCode.INVALID_TIME_RANGE


def test_zero_duration_element_is_rejected() -> None:
    with pytest.raises(CoreError) as error:
        SubtitleElement("element-s", "hi", TimeRange(_seconds(1), Time.zero()))

    assert error.value.code is ErrorCode.INVALID_TIME_RANGE


def test_negative_clip_range_is_rejected() -> None:
    with pytest.raises(CoreError) as error:
        SubtitleElement(
            "element-s",
            "hi",
            TimeRange(_seconds(-1), _seconds(2)),
        )

    assert error.value.code is ErrorCode.INVALID_TIME_RANGE


def test_subtitle_text_must_be_a_string() -> None:
    with pytest.raises(CoreError) as error:
        SubtitleElement(
            "element-s",
            12,  # type: ignore[arg-type]
            TimeRange(_seconds(1), _seconds(2)),
        )

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_audio_muted_must_be_a_boolean() -> None:
    with pytest.raises(CoreError) as error:
        AudioElement(
            "element-a",
            "asset-1",
            "stream-a",
            TimeRange(_seconds(5), _seconds(4)),
            TimeRange(_seconds(0), _seconds(4)),
            ConformPolicy.NONE,
            muted=1,  # type: ignore[arg-type]
        )

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_video_element_has_no_muted_field() -> None:
    assert not hasattr(_video(), "muted")


def test_unsupported_conform_value_is_rejected() -> None:
    with pytest.raises(CoreError) as error:
        VideoElement(
            "element-v",
            "asset-1",
            "stream-v",
            TimeRange(_seconds(20), Time.seconds(10)),
            TimeRange(Time.zero(), Time.seconds(10)),
            "nearest",  # type: ignore[arg-type]
        )

    assert error.value.code is ErrorCode.UNSUPPORTED_CONFORM


def test_clip_rejects_a_second_video_element() -> None:
    with pytest.raises(CoreError) as error:
        _clip(
            _video(element_id="element-v1"),
            _video(element_id="element-v2", source_start=40),
            primary="element-v1",
        )

    assert error.value.code is ErrorCode.INVALID_CLIP
    assert error.value.details["first_video_element_id"] == "element-v1"


def test_clip_accepts_one_video_with_multiple_audio_and_subtitle() -> None:
    clip = _clip(
        _video(element_id="element-v"),
        _audio(element_id="element-a1", clip_start=0, clip_duration=10),
        _audio(
            element_id="element-a2",
            clip_start=Fraction(1, 2),
            clip_duration=9,
            source_start=Fraction(31, 2),
        ),
        _subtitle(element_id="element-s1", clip_start=1, clip_duration=3),
        _subtitle(element_id="element-s2", clip_start=5, clip_duration=2, text="Bye"),
        primary="element-v",
    )

    assert [element.id for element in clip.elements] == [
        "element-v",
        "element-a1",
        "element-a2",
        "element-s1",
        "element-s2",
    ]
    assert len(clip.video_elements) == 1
    assert len(clip.audio_elements) == 2
    assert len(clip.subtitle_elements) == 2
    assert clip.is_subtitle_only is False

    _validate(clip)


def test_clip_accepts_multiple_audio_without_any_video() -> None:
    clip = _clip(
        _audio(element_id="element-a1", clip_start=0, clip_duration=4),
        _audio(
            element_id="element-a2",
            clip_start=4,
            clip_duration=4,
            source_start=Fraction(21, 2),
        ),
        primary="element-a1",
        duration=8,
    )

    assert clip.has_visual_elements is False
    assert clip.is_subtitle_only is False

    _validate(clip)


# --------------------------------------------------------------------------
# Project aware validation
# --------------------------------------------------------------------------


def test_valid_clip_passes_project_validation() -> None:
    _validate(_clip(_video(), _audio(clip_start=Fraction(1, 2), clip_duration=9), _subtitle()))


def test_video_element_absolute_boundaries_must_align_to_edit_rate() -> None:
    clip = _clip(
        _video(clip_start=0, clip_duration=10),
        start=Fraction(201, 2),
        duration=10,
    )

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.FRAME_MISALIGNED


def test_video_source_boundaries_must_align_to_source_frames() -> None:
    clip = _clip(
        _video(source_start=Fraction(41, 2), clip_duration=10, source_duration=10)
    )

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.FRAME_MISALIGNED


def test_audio_element_may_use_unaligned_local_and_source_times() -> None:
    clip = _clip(
        _audio(
            clip_start=Fraction(1, 3),
            clip_duration=Fraction(22, 3),
            source_start=Fraction(11, 7),
        ),
        primary="element-a",
    )

    _validate(clip)

    assert clip.timeline_range.start == _seconds(100)


def test_audio_only_clip_does_not_require_aligned_timeline_range() -> None:
    clip = _clip(
        _audio(clip_start=0, clip_duration=Fraction(9, 2)),
        primary="element-a",
        start=Fraction(401, 4),
        duration=Fraction(9, 2),
    )

    _validate(clip)


def test_clip_with_video_must_have_aligned_container_range() -> None:
    clip = _clip(_video(), start=Fraction(201, 2), duration=10)

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.FRAME_MISALIGNED


def test_subtitle_only_clip_must_have_aligned_container_range() -> None:
    clip = _clip(
        _subtitle(clip_start=0, clip_duration=2),
        primary="element-s",
        start=Fraction(201, 2),
        duration=2,
    )

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.FRAME_MISALIGNED


def test_subtitle_element_absolute_boundaries_must_align() -> None:
    clip = _clip(
        _subtitle(clip_start=Fraction(1, 2), clip_duration=2),
        primary="element-s",
    )

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.FRAME_MISALIGNED


def test_audio_element_rejects_conform() -> None:
    clip = _clip(
        AudioElement(
            "element-a",
            "asset-1",
            "stream-a",
            TimeRange(_seconds(5), _seconds(4)),
            TimeRange(_seconds(0), _seconds(4)),
            ConformPolicy.NEAREST_FRAME,
        ),
        primary="element-a",
    )

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.UNSUPPORTED_CONFORM


def test_video_element_must_reference_a_video_stream() -> None:
    clip = _clip(_video(stream_id="stream-a"))

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.TRACK_TYPE_MISMATCH


def test_audio_element_must_reference_an_audio_stream() -> None:
    clip = _clip(
        AudioElement(
            "element-a",
            "asset-1",
            "stream-v",
            TimeRange(_seconds(5), _seconds(4)),
            TimeRange(_seconds(0), _seconds(4)),
        ),
        primary="element-a",
    )

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.TRACK_TYPE_MISMATCH


def test_missing_asset_is_rejected() -> None:
    clip = _clip(_video(asset_id="asset-missing"))

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.ENTITY_NOT_FOUND


def test_source_range_may_not_exceed_stream_duration() -> None:
    clip = _clip(_video(source_start=55, clip_duration=10, source_duration=10))

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.SOURCE_OUT_OF_BOUNDS


def test_unknown_source_frame_rate_forbids_conform() -> None:
    clip = _clip(
        _video(conform=ConformPolicy.NEAREST_FRAME),
    )
    assets = {"asset-1": _asset(video_rate=None)}

    with pytest.raises(CoreError) as error:
        _validate(clip, assets=assets)

    assert error.value.code is ErrorCode.UNSUPPORTED_CONFORM


def test_incompatible_source_rate_requires_conform() -> None:
    clip = _clip(_video())
    assets = {"asset-1": _asset(video_rate=FrameRate(30))}

    with pytest.raises(CoreError) as error:
        _validate(clip, assets=assets)

    assert error.value.code is ErrorCode.CONFORM_REQUIRED


def test_conform_nearest_frame_is_accepted_with_known_rate() -> None:
    clip = _clip(
        VideoElement(
            "element-v",
            "asset-1",
            "stream-v",
            TimeRange(_seconds(20), _seconds(10)),
            TimeRange(Time.zero(), Time.seconds(10)),
            ConformPolicy.NEAREST_FRAME,
        )
    )
    assets = {"asset-1": _asset(video_rate=FrameRate(30))}

    _validate(clip, assets=assets)
