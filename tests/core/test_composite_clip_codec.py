"""Focused tests for the target Project JSON v0.5 Clip/Element codec."""

from __future__ import annotations

from copy import deepcopy
from fractions import Fraction

import pytest

from movix.core import ConformPolicy, CoreError, FrameRate, Time, TimeRange
from movix.core._clip import (
    AudioElement,
    Clip,
    ClipCompositing,
    TrackKind,
    SubtitleElement,
    VideoElement,
)
from movix.core._clip_codec import (
    CLIP_DOCUMENT_TYPE,
    TRACK_KIND_MEDIA_TOKEN,
    TRACK_KIND_SUBTITLE_TOKEN,
    clip_document,
    track_kind_token,
    parse_clip,
    parse_track_kind,
)
from movix.core._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
)


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _video(element_id: str = "element-v") -> VideoElement:
    return VideoElement(
        element_id,
        "asset-1",
        "stream-v",
        TimeRange(_seconds(20), _seconds(10)),
        TimeRange(_seconds(0), _seconds(10)),
        ConformPolicy.NONE,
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


def _subtitle(element_id: str = "element-s") -> SubtitleElement:
    return SubtitleElement(
        element_id,
        "Hello",
        TimeRange(_seconds(1), _seconds(3)),
    )


def _clip(
    *elements: object,
    primary: str = "element-v",
    clip_id: str = "clip-a",
) -> Clip:
    resolved = tuple(elements)  # type: ignore[arg-type]
    return Clip(
        clip_id,
        "Shot 01",
        TimeRange(_seconds(100), _seconds(10)),
        resolved,
        primary_element_id=primary,
        compositing=(
            ClipCompositing()
            if any(isinstance(item, VideoElement) for item in resolved)
            else None
        ),
    )


def test_clip_round_trips_through_the_v05_document() -> None:
    clip = _clip(
        _video(),
        _audio(clip_start=Fraction(1, 2), clip_duration=9, muted=True),
        _subtitle(),
        primary="element-v",
    )

    document = clip_document(clip)
    restored = parse_clip(document, "clip")

    assert restored.id == clip.id
    assert restored.name == clip.name
    assert restored.timeline_range == clip.timeline_range
    assert restored.primary_element_id == clip.primary_element_id
    assert [element.id for element in restored.elements] == [
        element.id for element in clip.elements
    ]
    assert [element.kind for element in restored.elements] == [
        element.kind for element in clip.elements
    ]
    assert restored.audio_elements[0].muted is True
    assert restored.audio_elements[0].clip_range.start == _seconds(Fraction(1, 2))
    assert restored.subtitle_elements[0].text == "Hello"
    assert restored == clip


def test_audio_only_clip_round_trips_with_multiple_audio_elements() -> None:
    clip = _clip(
        _audio(element_id="element-a1", clip_start=0, clip_duration=4),
        _audio(
            element_id="element-a2",
            clip_start=4,
            clip_duration=4,
            source_start=Fraction(21, 2),
        ),
        primary="element-a1",
        clip_id="clip-b",
    )

    restored = parse_clip(clip_document(clip), "clip")

    assert len(restored.audio_elements) == 2
    assert restored == clip
    assert track_kind_token(restored) == TRACK_KIND_MEDIA_TOKEN


def test_clip_document_uses_closed_v06_fields_only() -> None:
    document = clip_document(_clip(_video(), _audio(), _subtitle()))

    assert set(document) == {
        "type",
        "id",
        "name",
        "primary_element_id",
        "timeline_range",
        "elements",
        "metadata",
        "compositing",
        "effects",
        "color",
    }
    assert document["type"] == CLIP_DOCUMENT_TYPE
    # Legacy clip level fields are gone; they live on elements now.
    assert "asset_id" not in document
    assert "stream_id" not in document
    assert "source_range" not in document
    assert "conform" not in document
    assert "muted" not in document
    assert "av_clip_links" not in document


def test_element_documents_are_kind_exact() -> None:
    document = clip_document(_clip(_video(), _audio(), _subtitle()))
    video, audio, subtitle = document["elements"]  # type: ignore[misc]

    assert video["kind"] == "video"
    assert "muted" not in video
    assert set(video) == {
        "kind",
        "id",
        "asset_id",
        "stream_id",
        "source_range",
        "clip_range",
        "conform",
    }
    assert audio["kind"] == "audio"
    assert audio["muted"] is False
    assert set(audio) == set(video) | {"muted", "mix"}
    assert subtitle["kind"] == "subtitle"
    assert set(subtitle) == {"kind", "id", "text", "clip_range"}


def test_track_kind_token_reflects_clip_content() -> None:
    assert track_kind_token(_clip(_video())) == TRACK_KIND_MEDIA_TOKEN
    assert (
        track_kind_token(_clip(_audio(), primary="element-a"))
        == TRACK_KIND_MEDIA_TOKEN
    )
    assert (
        track_kind_token(_clip(_subtitle(), primary="element-s"))
        == TRACK_KIND_SUBTITLE_TOKEN
    )


def test_track_kind_token_rejects_legacy_and_unknown_values() -> None:
    assert (
        parse_track_kind("media", "kind")
        is TrackKind.MEDIA
    )
    assert (
        parse_track_kind("subtitle", "kind")
        is TrackKind.SUBTITLE
    )
    for legacy in ("video", "audio", "image", ""):
        with pytest.raises(ProjectFormatError) as error:
            parse_track_kind(legacy, "kind")
        assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD


def test_clip_document_rejects_unknown_field() -> None:
    document = clip_document(_clip(_video()))
    document["av_clip_links"] = []

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.UNKNOWN_FIELD


def test_clip_document_rejects_missing_field() -> None:
    document = clip_document(_clip(_video()))
    del document["primary_element_id"]

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.MISSING_FIELD


def test_clip_document_rejects_legacy_item_type() -> None:
    document = clip_document(_clip(_video()))
    document["type"] = "media"

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD


def test_element_document_rejects_unknown_kind() -> None:
    document = clip_document(_clip(_video()))
    document["elements"][0]["kind"] = "image"  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD


def test_video_element_document_rejects_muted_field() -> None:
    document = clip_document(_clip(_video()))
    document["elements"][0]["muted"] = False  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.UNKNOWN_FIELD


def test_audio_element_document_requires_muted_field() -> None:
    document = clip_document(_clip(_audio(), primary="element-a"))
    del document["elements"][0]["muted"]  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.MISSING_FIELD


def test_second_video_element_is_rejected_through_the_core_invariant() -> None:
    document = clip_document(_clip(_video()))
    second = deepcopy(document["elements"][0])  # type: ignore[index]
    second["id"] = "element-v2"
    document["elements"].append(second)  # type: ignore[union-attr]

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.MODEL_INVALID
    assert error.value.cause_code == "invalid_clip"


def test_clip_range_outside_the_container_is_rejected() -> None:
    document = clip_document(_clip(_video()))
    document["elements"][0]["clip_range"] = {  # type: ignore[index]
        "start": {"value": 0, "timescale": 1},
        "duration": {"value": 20, "timescale": 1},
    }

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    # Exact-time / range violations map to INVALID_FIELD, matching the v0.4 reader.
    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD
    assert error.value.cause_code == "invalid_time_range"


def test_empty_elements_are_rejected() -> None:
    document = clip_document(_clip(_video()))
    document["elements"] = []

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.MODEL_INVALID
    assert error.value.cause_code == "invalid_clip"


def test_unresolvable_primary_element_is_rejected() -> None:
    document = clip_document(_clip(_video()))
    document["primary_element_id"] = "element-missing"

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.MODEL_INVALID
    assert error.value.cause_code == "invalid_clip"


def test_non_boolean_muted_is_rejected() -> None:
    document = clip_document(_clip(_audio(), primary="element-a"))
    document["elements"][0]["muted"] = "false"  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD


def test_malformed_time_is_rejected() -> None:
    document = clip_document(_clip(_video()))
    document["timeline_range"]["start"]["timescale"] = 0  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as error:
        parse_clip(document, "clip")

    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD


def test_parse_clip_requires_a_clip_value() -> None:
    with pytest.raises(TypeError):
        clip_document("not-a-clip")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        track_kind_token("not-a-clip")  # type: ignore[arg-type]


def test_element_identity_fields_are_stable_across_round_trip() -> None:
    clip = _clip(_video(), _audio(), _subtitle())
    restored = parse_clip(clip_document(clip), "clip")

    assert restored.primary_element is restored.elements[0]
    for original, result in zip(clip.elements, restored.elements):
        assert original.id == result.id
        assert original.clip_range == result.clip_range
        assert original.kind == result.kind


def test_video_and_audio_source_mapping_survive_round_trip_exactly() -> None:
    audio = _audio(
        clip_start=Fraction(1, 3),
        clip_duration=Fraction(22, 3),
        source_start=Fraction(11, 7),
    )
    clip = _clip(_video(), audio)

    restored = parse_clip(clip_document(clip), "clip")

    assert restored.audio_elements[0].clip_range.start == _seconds(Fraction(1, 3))
    assert restored.audio_elements[0].source_range.start == _seconds(Fraction(11, 7))
    assert restored.video_elements[0].source_range == clip.video_elements[0].source_range
