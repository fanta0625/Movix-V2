"""Focused tests for composite Clip element algebra (Trim / Split / Slip).

Owns the rules of [Sequence / Program Model §15.6]: per-Element truncation and
removal, the "never auto-extend an interior Element" rule, the source anchor
(``source_range.start`` belongs to the Element's own start), and Split identity
assignment.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import CoreError, ErrorCode, Time, TimeRange
from movix.core._clip import (
    AudioElement,
    Clip,
    ClipCompositing,
    SubtitleElement,
    VideoElement,
)
from movix.core._clip_edit import (
    slip_clip,
    split_clip,
    trim_clip_end,
    trim_clip_start,
)


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _video(
    *,
    element_id: str = "element-v",
    clip_start: str | int | Fraction = 0,
    clip_duration: str | int | Fraction = 10,
    source_start: str | int | Fraction = 20,
) -> VideoElement:
    return VideoElement(
        element_id,
        "asset-1",
        "stream-v",
        TimeRange(_seconds(source_start), _seconds(clip_duration)),
        TimeRange(_seconds(clip_start), _seconds(clip_duration)),
    )


def _audio(
    *,
    element_id: str = "element-a",
    clip_start: str | int | Fraction = Fraction(1, 2),
    clip_duration: str | int | Fraction = 9,
    source_start: str | int | Fraction = 5,
) -> AudioElement:
    return AudioElement(
        element_id,
        "asset-1",
        "stream-a",
        TimeRange(_seconds(source_start), _seconds(clip_duration)),
        TimeRange(_seconds(clip_start), _seconds(clip_duration)),
    )


def _subtitle(
    *,
    element_id: str = "element-s",
    clip_start: str | int | Fraction = 1,
    clip_duration: str | int | Fraction = 3,
) -> SubtitleElement:
    return SubtitleElement(
        element_id,
        "Cue",
        TimeRange(_seconds(clip_start), _seconds(clip_duration)),
    )


def _clip(*elements: object, clip_id: str = "clip-a") -> Clip:
    resolved = tuple(elements)  # type: ignore[arg-type]
    return Clip(
        clip_id,
        "Shot",
        TimeRange(_seconds(100), _seconds(10)),
        resolved,
        primary_element_id="element-v",
        compositing=(
            ClipCompositing()
            if any(isinstance(item, VideoElement) for item in resolved)
            else None
        ),
    )


# --------------------------------------------------------------------------
# §15.6.1 example A: inward trim, removal, and reverse trim != Undo
# --------------------------------------------------------------------------


def test_inward_trim_start_truncates_each_element_and_keeps_the_anchor() -> None:
    clip = _clip(_video(), _audio(), _subtitle())

    trimmed = trim_clip_start(clip, _seconds(102))

    assert trimmed.timeline_range == TimeRange(_seconds(102), _seconds(8))
    video, audio, subtitle = trimmed.elements
    # Video: left cut of 2s moves its stream-local source start by 2s.
    assert video.clip_range == TimeRange(_seconds(0), _seconds(8))
    assert video.source_range == TimeRange(_seconds(22), _seconds(8))
    # Delayed audio: still 0.5s behind the container origin, cut by 2s.
    assert audio.clip_range == TimeRange(_seconds(0), _seconds(Fraction(15, 2)))
    assert audio.source_range == TimeRange(_seconds(Fraction(13, 2)), _seconds(Fraction(15, 2)))
    # Subtitle has no source window.
    assert subtitle.clip_range == TimeRange(_seconds(0), _seconds(2))
    assert trimmed.primary_element_id == "element-v"


def test_second_inward_trim_removes_an_element_and_reselects_primary() -> None:
    trimmed = trim_clip_start(_clip(_video(), _audio(), _subtitle()), _seconds(102))

    shorter = trim_clip_start(trimmed, _seconds(105))

    assert shorter.timeline_range == TimeRange(_seconds(105), _seconds(5))
    assert [element.id for element in shorter.elements] == [
        "element-v",
        "element-a",
    ]
    video, audio = shorter.elements
    assert video.clip_range == TimeRange(_seconds(0), _seconds(5))
    assert video.source_range == TimeRange(_seconds(25), _seconds(5))
    assert audio.clip_range == TimeRange(_seconds(0), _seconds(Fraction(9, 2)))
    assert audio.source_range == TimeRange(_seconds(Fraction(19, 2)), _seconds(Fraction(9, 2)))


def test_reverse_trim_restores_flush_elements_but_not_removed_ones() -> None:
    clip = _clip(_video(), _audio(), _subtitle())
    trimmed = trim_clip_start(clip, _seconds(102))
    shorter = trim_clip_start(trimmed, _seconds(105))

    restored = trim_clip_start(shorter, _seconds(102))

    assert [element.id for element in restored.elements] == [
        "element-v",
        "element-a",
    ]
    video, audio = restored.elements
    assert video.clip_range == TimeRange(_seconds(0), _seconds(8))
    assert video.source_range == TimeRange(_seconds(22), _seconds(8))
    assert audio.clip_range == TimeRange(_seconds(0), _seconds(Fraction(15, 2)))
    assert restored.timeline_range == trimmed.timeline_range
    # The dropped subtitle does not come back: only Undo can restore it.
    assert "element-s" not in {element.id for element in restored.elements}


def test_trim_start_rejects_a_result_without_elements() -> None:
    clip = _clip(_video(element_id="element-v", clip_duration=2))

    with pytest.raises(CoreError) as error:
        trim_clip_start(clip, _seconds(102))

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_trim_start_rejects_a_point_at_or_after_the_clip_end() -> None:
    clip = _clip(_video())

    with pytest.raises(CoreError) as error:
        trim_clip_start(clip, _seconds(110))

    assert error.value.code is ErrorCode.INVALID_TIME_RANGE


def test_trim_start_with_the_same_start_is_a_no_op() -> None:
    clip = _clip(_video())

    assert trim_clip_start(clip, _seconds(100)) is clip


# --------------------------------------------------------------------------
# Trim end
# --------------------------------------------------------------------------


def test_outward_trim_end_extends_only_flush_elements() -> None:
    video = _video(clip_start=0, clip_duration=10)
    interior = _audio(
        element_id="element-a",
        clip_start=2,
        clip_duration=6,
        source_start=5,
    )
    clip = _clip(video, interior)

    trimmed = trim_clip_end(clip, _seconds(112))

    assert trimmed.timeline_range == TimeRange(_seconds(100), _seconds(12))
    extended, untouched = trimmed.elements
    assert extended.clip_range == TimeRange(_seconds(0), _seconds(12))
    assert extended.source_range == TimeRange(_seconds(20), _seconds(12))
    # The interior short element is never stretched into the new tail.
    assert untouched.clip_range == TimeRange(_seconds(2), _seconds(6))
    assert untouched.source_range == TimeRange(_seconds(5), _seconds(6))


def test_inward_trim_end_truncates_partially_intersecting_elements() -> None:
    clip = _clip(_video(), _audio())

    trimmed = trim_clip_end(clip, _seconds(109))

    assert trimmed.timeline_range == TimeRange(_seconds(100), _seconds(9))
    video, audio = trimmed.elements
    assert video.clip_range == TimeRange(_seconds(0), _seconds(9))
    assert video.source_range == TimeRange(_seconds(20), _seconds(9))
    assert audio.clip_range == TimeRange(_seconds(Fraction(1, 2)), _seconds(Fraction(17, 2)))
    assert audio.source_range == TimeRange(_seconds(5), _seconds(Fraction(17, 2)))


def test_trim_end_drops_an_element_entirely_after_the_new_end() -> None:
    clip = _clip(
        _video(clip_start=0, clip_duration=2),
        _audio(element_id="element-a", clip_start=5, clip_duration=3),
    )

    trimmed = trim_clip_end(clip, _seconds(103))

    assert [element.id for element in trimmed.elements] == ["element-v"]
    video = trimmed.video_elements[0]
    assert video.source_range.duration == video.clip_range.duration


def test_trim_end_rejects_a_result_without_elements() -> None:
    # The only element starts after the new end, so nothing survives.
    clip = _clip(_video(clip_start=5, clip_duration=2))

    with pytest.raises(CoreError) as error:
        trim_clip_end(clip, _seconds(103))

    assert error.value.code is ErrorCode.INVALID_CLIP


# --------------------------------------------------------------------------
# Slip
# --------------------------------------------------------------------------


def test_slip_moves_only_the_source_window() -> None:
    clip = _clip(_video(), _audio(), _subtitle())

    slipped = slip_clip(clip, _seconds(2))

    assert slipped.timeline_range == clip.timeline_range
    video, audio, subtitle = slipped.elements
    assert video.clip_range == clip.video_elements[0].clip_range
    assert video.source_range == TimeRange(_seconds(22), _seconds(10))
    assert audio.source_range == TimeRange(_seconds(7), _seconds(9))
    # Subtitles have no source window and are untouched.
    assert subtitle == clip.subtitle_elements[0]
    assert slipped.primary_element_id == clip.primary_element_id
    assert [element.id for element in slipped.elements] == [
        element.id for element in clip.elements
    ]


def test_slip_backwards_and_zero_delta() -> None:
    clip = _clip(_video())

    assert slip_clip(clip, _seconds(0)) is clip
    assert slip_clip(clip, _seconds(-5)).video_elements[0].source_range == (
        TimeRange(_seconds(15), _seconds(10))
    )


# --------------------------------------------------------------------------
# Split
# --------------------------------------------------------------------------


def test_split_assigns_identity_per_side_and_per_element() -> None:
    clip = _clip(_video(), _audio(), _subtitle())

    left, right = split_clip(
        clip,
        _seconds(102),
        new_clip_id="clip-b",
        new_element_ids=("element-v2", "element-a2", "element-s2"),
    )

    assert left.id == "clip-a"
    assert left.timeline_range == TimeRange(_seconds(100), _seconds(2))
    assert right.id == "clip-b"
    assert right.timeline_range == TimeRange(_seconds(102), _seconds(8))
    # Left keeps every original Element ID and the original primary.
    assert [element.id for element in left.elements] == [
        "element-v",
        "element-a",
        "element-s",
    ]
    assert left.primary_element_id == "element-v"
    # Right gets the caller-supplied IDs and its own first Element as primary.
    assert [element.id for element in right.elements] == [
        "element-v2",
        "element-a2",
        "element-s2",
    ]
    assert right.primary_element_id == "element-v2"
    # Sources continue from the split point.
    assert left.video_elements[0].source_range == TimeRange(_seconds(20), _seconds(2))
    assert right.video_elements[0].source_range == TimeRange(_seconds(22), _seconds(8))
    assert left.audio_elements[0].source_range == TimeRange(
        _seconds(5), _seconds(Fraction(3, 2))
    )
    assert right.audio_elements[0].source_range == TimeRange(
        _seconds(Fraction(13, 2)), _seconds(Fraction(15, 2))
    )
    for element in (*left.elements, *right.elements):
        if not isinstance(element, SubtitleElement):
            assert element.source_range.duration == element.clip_range.duration


def test_split_keeps_elements_that_lie_wholly_on_one_side() -> None:
    clip = _clip(
        _video(clip_start=0, clip_duration=2),
        _audio(element_id="element-a", clip_start=5, clip_duration=3, source_start=5),
    )

    left, right = split_clip(
        clip,
        _seconds(104),
        new_clip_id="clip-b",
        new_element_ids=(),
    )

    assert [element.id for element in left.elements] == ["element-v"]
    assert [element.id for element in right.elements] == ["element-a"]
    assert right.elements[0].clip_range == TimeRange(_seconds(1), _seconds(3))
    assert right.elements[0].source_range == TimeRange(_seconds(5), _seconds(3))


def test_split_reselects_primary_when_it_lives_on_the_right() -> None:
    # No element crosses the cut, so no new Element ID is needed.
    clip = Clip(
        "clip-a",
        "Shot",
        TimeRange(_seconds(100), _seconds(10)),
        (
            _video(element_id="element-v", clip_start=6, clip_duration=4),
            _audio(element_id="element-a", clip_start=0, clip_duration=4),
        ),
        primary_element_id="element-v",
        compositing=ClipCompositing(),
    )

    left, right = split_clip(
        clip,
        _seconds(104),
        new_clip_id="clip-b",
        new_element_ids=(),
    )

    assert [element.id for element in left.elements] == ["element-a"]
    assert left.primary_element_id == "element-a"
    # The original primary survived on the right, so it stays primary there.
    assert [element.id for element in right.elements] == ["element-v"]
    assert right.primary_element_id == "element-v"


def test_split_rejects_wrong_identity_supply_and_boundaries() -> None:
    clip = _clip(_video(), _audio(), _subtitle())

    with pytest.raises(CoreError) as missing:
        split_clip(
            clip,
            _seconds(102),
            new_clip_id="clip-b",
            new_element_ids=("element-v2",),
        )
    assert missing.value.code is ErrorCode.INVALID_CLIP

    with pytest.raises(CoreError) as extra:
        split_clip(
            clip,
            _seconds(102),
            new_clip_id="clip-b",
            new_element_ids=("a", "b", "c", "d"),
        )
    assert extra.value.code is ErrorCode.INVALID_CLIP

    with pytest.raises(CoreError) as reused_clip:
        split_clip(
            clip,
            _seconds(102),
            new_clip_id="clip-a",
            new_element_ids=("a", "b", "c"),
        )
    assert reused_clip.value.code is ErrorCode.DUPLICATE_ID

    with pytest.raises(CoreError) as reused_element:
        split_clip(
            clip,
            _seconds(102),
            new_clip_id="clip-b",
            new_element_ids=("element-v", "b", "c"),
        )
    assert reused_element.value.code is ErrorCode.DUPLICATE_ID

    for boundary in (_seconds(100), _seconds(110)):
        with pytest.raises(CoreError) as error:
            split_clip(
                clip,
                boundary,
                new_clip_id="clip-b",
                new_element_ids=("a", "b", "c"),
            )
        assert error.value.code is ErrorCode.INVALID_TIME_RANGE


def test_split_rejects_a_side_without_elements() -> None:
    # Every element ends before the split point, so the right side is empty.
    clip = _clip(
        _video(clip_start=0, clip_duration=4),
        _audio(element_id="element-a", clip_start=0, clip_duration=2),
    )

    with pytest.raises(CoreError) as error:
        split_clip(
            clip,
            _seconds(105),
            new_clip_id="clip-b",
            new_element_ids=(),
        )

    assert error.value.code is ErrorCode.INVALID_CLIP

def test_outward_trim_end_extends_a_flush_element_with_non_zero_offset() -> None:
    """A flush Element with ``clip_range.start == 2`` must keep that offset.

    Regression for reading ``clip_range.end + epsilon`` as a duration: with a
    non-zero start that produced ``[2, 14)`` instead of ``[2, 12)``.
    """

    video = _video(clip_start=0, clip_duration=10, source_start=20)
    delayed = _audio(
        element_id="element-a",
        clip_start=2,
        clip_duration=8,
        source_start=5,
    )
    interior = _audio(
        element_id="element-a2",
        clip_start=4,
        clip_duration=2,
        source_start=40,
    )
    clip = _clip(video, delayed, interior)

    trimmed = trim_clip_end(clip, _seconds(112))

    assert trimmed.timeline_range == TimeRange(_seconds(100), _seconds(12))
    extended_video, extended_audio, untouched = trimmed.elements
    assert extended_video.clip_range == TimeRange(_seconds(0), _seconds(12))
    assert extended_video.source_range == TimeRange(_seconds(20), _seconds(12))
    # Non-zero start, duration 8 -> 10, so the range is [2, 12).
    assert extended_audio.clip_range == TimeRange(_seconds(2), _seconds(10))
    # Source start is unchanged; only its duration grows with the container.
    assert extended_audio.source_range == TimeRange(_seconds(5), _seconds(10))
    # An Element that is not flush with the old end is completely unchanged.
    assert untouched == clip.elements[2]
    for element in trimmed.elements:
        if not isinstance(element, SubtitleElement):
            assert element.source_range.duration == element.clip_range.duration
