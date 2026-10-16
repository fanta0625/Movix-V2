"""Focused tests for composite Clip element detach (Core domain rules)."""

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
from movix.core._detach import detach_clip_elements


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _clip(*, metadata: dict | None = None) -> Clip:
    return Clip(
        "clip-a",
        "Shot",
        TimeRange(_seconds(100), _seconds(10)),
        (
            VideoElement(
                "element-v",
                "asset-1",
                "stream-v",
                TimeRange(_seconds(20), _seconds(10)),
                TimeRange(_seconds(0), _seconds(10)),
            ),
            AudioElement(
                "element-a1",
                "asset-1",
                "stream-a1",
                TimeRange(_seconds(5), _seconds(9)),
                TimeRange(_seconds(Fraction(1, 2)), _seconds(9)),
                muted=True,
            ),
            AudioElement(
                "element-a2",
                "asset-1",
                "stream-a2",
                TimeRange(_seconds(30), _seconds(3)),
                TimeRange(_seconds(Fraction(13, 2)), _seconds(3)),
            ),
            SubtitleElement(
                "element-s",
                "Hello",
                TimeRange(_seconds(1), _seconds(3)),
            ),
        ),
        primary_element_id="element-v",
        metadata=metadata,
        compositing=ClipCompositing(),
    )


def test_partial_detach_keeps_container_identity_and_timing() -> None:
    clip = _clip()
    result = detach_clip_elements(clip, ["element-a1"], new_clip_ids=["clip-b"])

    assert result.original_id_owner == "remaining"
    assert result.remaining is not None
    remaining = result.remaining
    assert remaining.id == "clip-a"
    assert remaining.name == "Shot"
    assert remaining.timeline_range == clip.timeline_range
    assert [element.id for element in remaining.elements] == [
        "element-v",
        "element-a2",
        "element-s",
    ]
    assert remaining.primary_element_id == "element-v"

    assert len(result.detached) == 1
    detached = result.detached[0]
    assert detached.id == "clip-b"
    assert detached.timeline_range == clip.timeline_range
    assert detached.primary_element_id == "element-a1"
    assert [element.id for element in detached.elements] == ["element-a1"]
    # Element identity and exact mapping are preserved.
    assert detached.audio_elements[0] == clip.audio_elements[0]
    assert detached.audio_elements[0].muted is True
    assert detached.audio_elements[0].clip_range.start == _seconds(Fraction(1, 2))
    assert detached.audio_elements[0].source_range.start == _seconds(5)


def test_partial_detach_of_primary_reselects_first_remaining_element() -> None:
    clip = _clip()
    result = detach_clip_elements(clip, ["element-v"], new_clip_ids=["clip-b"])

    assert result.remaining is not None
    assert result.remaining.id == "clip-a"
    assert result.remaining.primary_element_id == "element-a1"
    assert [element.id for element in result.remaining.elements] == [
        "element-a1",
        "element-a2",
        "element-s",
    ]
    assert result.detached[0].video_elements[0] == clip.video_elements[0]


def test_detach_all_primary_result_inherits_the_original_clip_id() -> None:
    clip = _clip()
    result = detach_clip_elements(clip, new_clip_ids=["clip-b", "clip-c", "clip-d"])

    assert result.remaining is None
    assert result.original_id_owner == "detached"
    assert [item.id for item in result.detached] == [
        "clip-a",
        "clip-b",
        "clip-c",
        "clip-d",
    ]
    assert [item.elements[0].id for item in result.detached] == [
        "element-v",
        "element-a1",
        "element-a2",
        "element-s",
    ]
    for item in result.detached:
        assert item.primary_element_id == item.elements[0].id
        assert item.timeline_range == clip.timeline_range
        assert len(item.elements) == 1


def test_detached_results_are_fully_independent() -> None:
    clip = _clip()
    result = detach_clip_elements(clip, new_clip_ids=["clip-b", "clip-c", "clip-d"])

    # Same Asset/Stream references are allowed, but no container identity,
    # timeline range or element is shared by object identity.
    ids = {item.id for item in result.detached}
    assert ids == {"clip-a", "clip-b", "clip-c", "clip-d"}
    for item in result.detached:
        assert item is not clip
        assert item.elements[0].id in {
            "element-v",
            "element-a1",
            "element-a2",
            "element-s",
        }


def test_element_ids_input_order_does_not_reorder_results() -> None:
    clip = _clip()
    result = detach_clip_elements(
        clip,
        ["element-s", "element-a1"],
        new_clip_ids=["clip-b", "clip-c"],
    )

    assert [item.elements[0].id for item in result.detached] == [
        "element-a1",
        "element-s",
    ]


def test_container_metadata_is_copied_to_every_result() -> None:
    clip = _clip(metadata={"movix.note": "keep"})
    result = detach_clip_elements(clip, ["element-a1"], new_clip_ids=["clip-b"])

    assert result.remaining is not None
    assert result.remaining.metadata["movix.note"] == "keep"
    assert result.detached[0].metadata["movix.note"] == "keep"


def test_new_clip_id_count_must_match_the_result_set() -> None:
    clip = _clip()

    with pytest.raises(CoreError) as error:
        detach_clip_elements(clip, ["element-a1"], new_clip_ids=["clip-b", "clip-c"])
    assert error.value.code is ErrorCode.INVALID_CLIP

    with pytest.raises(CoreError) as error:
        detach_clip_elements(clip, new_clip_ids=["clip-b"])
    assert error.value.code is ErrorCode.INVALID_CLIP


def test_detach_rejects_unknown_empty_and_duplicate_element_ids() -> None:
    clip = _clip()

    with pytest.raises(CoreError) as error:
        detach_clip_elements(clip, ["element-missing"], new_clip_ids=["clip-b"])
    assert error.value.code is ErrorCode.ENTITY_NOT_FOUND

    with pytest.raises(CoreError) as error:
        detach_clip_elements(clip, [], new_clip_ids=[])
    assert error.value.code is ErrorCode.INVALID_CLIP

    with pytest.raises(CoreError) as error:
        detach_clip_elements(
            clip,
            ["element-a1", "element-a1"],
            new_clip_ids=["clip-b"],
        )
    assert error.value.code is ErrorCode.DUPLICATE_ID


def test_detach_rejects_reused_and_duplicate_new_ids() -> None:
    clip = _clip()

    with pytest.raises(CoreError) as error:
        detach_clip_elements(clip, ["element-a1"], new_clip_ids=["clip-a"])
    assert error.value.code is ErrorCode.DUPLICATE_ID

    with pytest.raises(CoreError) as error:
        detach_clip_elements(clip, ["element-a1", "element-s"], new_clip_ids=["clip-b", "clip-b"])
    assert error.value.code is ErrorCode.DUPLICATE_ID


def test_detach_requires_a_clip() -> None:
    with pytest.raises(CoreError) as error:
        detach_clip_elements("not-a-clip", new_clip_ids=[])  # type: ignore[arg-type]

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_detach_all_of_a_single_element_clip_keeps_the_clip_id() -> None:
    single = Clip(
        "clip-only",
        "Solo",
        TimeRange(_seconds(0), _seconds(2)),
        (SubtitleElement("element-s", "Hi", TimeRange(_seconds(0), _seconds(2))),),
        primary_element_id="element-s",
    )
    result = detach_clip_elements(single, new_clip_ids=())

    assert result.remaining is None
    assert len(result.detached) == 1
    assert result.detached[0].id == "clip-only"
    assert result.detached[0].elements[0] is single.elements[0]
