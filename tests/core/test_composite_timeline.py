"""Focused tests for the target composite Track/Timeline graph and its codec."""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    CoreError,
    ErrorCode,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core._clip import (
    AudioElement,
    Clip,
    ClipCompositing,
    VideoElement,
)
from movix.core._timeline import Timeline, Track
from movix.core._timeline_codec import (
    TIMELINE_DOCUMENT_FIELDS,
    TRACK_DOCUMENT_FIELDS,
    parse_timeline,
    parse_track,
    timeline_document,
    track_document,
)
from movix.core._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
)


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _video(
    *,
    element_id: str = "element-v",
    asset_id: str = "asset-1",
    source_start: str | int | Fraction = 20,
) -> VideoElement:
    return VideoElement(
        element_id,
        asset_id,
        "stream-v",
        TimeRange(_seconds(source_start), _seconds(4)),
        TimeRange(_seconds(0), _seconds(4)),
    )


def _audio(
    *,
    element_id: str = "element-a",
    clip_start: str | int | Fraction = 0,
    clip_duration: str | int | Fraction = 4,
    muted: bool = False,
) -> AudioElement:
    return AudioElement(
        element_id,
        "asset-1",
        "stream-a",
        TimeRange(_seconds(5), _seconds(clip_duration)),
        TimeRange(_seconds(clip_start), _seconds(clip_duration)),
        muted=muted,
    )


def _caption(*, language: str = "en") -> CaptionTrack:
    return CaptionTrack(
        CaptionLanguage(language),
        CaptionStyle.default(font_family="Inter"),
        (CaptionCue("cue-1", "Hello", TimeRange(_seconds(0), _seconds(2))),),
    )


def _clip(
    *elements: object,
    clip_id: str = "clip-a",
    primary: str = "element-v",
    start: str | int | Fraction = 100,
    duration: str | int | Fraction = 4,
) -> Clip:
    resolved = tuple(elements)  # type: ignore[arg-type]
    return Clip(
        clip_id,
        "Shot",
        TimeRange(_seconds(start), _seconds(duration)),
        resolved,
        primary_element_id=primary,
        compositing=(
            ClipCompositing()
            if any(isinstance(item, VideoElement) for item in resolved)
            else None
        ),
    )


def _media_clip(
    *, clip_id: str = "clip-a", start: str | int | Fraction = 100
) -> Clip:
    return _clip(
        _video(element_id=f"{clip_id}-v"),
        _audio(element_id=f"{clip_id}-a", clip_duration=4),
        clip_id=clip_id,
        primary=f"{clip_id}-v",
        start=start,
    )


# --------------------------------------------------------------------------
# Track graph
# --------------------------------------------------------------------------


def test_media_track_holds_composite_media_clips() -> None:
    clip = _media_clip()
    track = Track("track-1", "V1", TrackKind.MEDIA, (clip,))

    assert track.items == (clip,)
    assert track.kind is TrackKind.MEDIA
    assert track.duration == _seconds(104)
    assert track.get_clip("clip-a") is clip


def test_track_sorts_clips_by_container_start() -> None:
    later = _media_clip(clip_id="clip-b", start=120)
    earlier = _media_clip(clip_id="clip-a", start=100)
    track = Track(
        "track-1", "V1", TrackKind.MEDIA, (later, earlier)
    )

    assert [item.id for item in track.items] == ["clip-a", "clip-b"]


def test_caption_track_rejects_media_clips() -> None:
    with pytest.raises(CoreError) as error:
        Track(
            "track-s",
            "S1",
            TrackKind.CAPTION,
            (_media_clip(),),
            caption=_caption(),
        )

    assert error.value.code is ErrorCode.TRACK_TYPE_MISMATCH


def test_caption_track_accepts_a_caption_payload_without_clips() -> None:
    caption = _caption()
    track = Track("track-s", "S1", TrackKind.CAPTION, caption=caption)

    assert track.items == ()
    assert track.caption is caption
    assert track.caption_cues[0].id == "cue-1"
    assert track.duration == _seconds(2)


def test_caption_track_rejects_mute_solo_and_audio_level() -> None:
    for keyword in ("muted", "soloed"):
        with pytest.raises(CoreError) as error:
            Track(
                "track-s",
                "S1",
                TrackKind.CAPTION,
                caption=_caption(),
                **{keyword: True},
            )
        assert error.value.code is ErrorCode.INVALID_TRACK

    with pytest.raises(CoreError) as error:
        Track(
            "track-s",
            "S1",
            TrackKind.CAPTION,
            caption=_caption(),
            audio_level_db=Fraction(-3),
        )
    assert error.value.code is ErrorCode.INVALID_TRACK


def test_media_track_rejects_a_caption_payload() -> None:
    with pytest.raises(CoreError) as error:
        Track(
            "track-1",
            "V1",
            TrackKind.MEDIA,
            (_media_clip(),),
            caption=_caption(),
        )

    assert error.value.code is ErrorCode.INVALID_TRACK


def test_caption_track_requires_a_caption_payload() -> None:
    with pytest.raises(CoreError) as error:
        Track("track-s", "S1", TrackKind.CAPTION)

    assert error.value.code is ErrorCode.INVALID_TRACK


def test_media_track_allows_mute_and_solo() -> None:
    track = Track(
        "track-1",
        "V1",
        TrackKind.MEDIA,
        (_media_clip(),),
        muted=True,
        soloed=True,
    )

    assert track.muted is True
    assert track.soloed is True


def test_track_rejects_overlapping_clip_containers() -> None:
    first = _media_clip(clip_id="clip-a", start=100)
    overlapping = _media_clip(clip_id="clip-b", start=102)

    with pytest.raises(CoreError) as error:
        Track(
            "track-1",
            "V1",
            TrackKind.MEDIA,
            (first, overlapping),
        )

    assert error.value.code is ErrorCode.CLIP_OVERLAP


def test_track_accepts_butt_joined_clip_containers() -> None:
    first = _media_clip(clip_id="clip-a", start=100)
    second = _media_clip(clip_id="clip-b", start=104)
    track = Track(
        "track-1", "V1", TrackKind.MEDIA, (first, second)
    )

    assert [item.id for item in track.items] == ["clip-a", "clip-b"]


def test_track_rejects_duplicate_clip_and_element_ids() -> None:
    with pytest.raises(CoreError) as error:
        Track(
            "track-1",
            "V1",
            TrackKind.MEDIA,
            (_media_clip(clip_id="clip-a"), _media_clip(clip_id="clip-a", start=120)),
        )
    assert error.value.code is ErrorCode.DUPLICATE_ID

    with pytest.raises(CoreError) as error:
        Track(
            "track-1",
            "V1",
            TrackKind.MEDIA,
            (
                _clip(
                    _video(element_id="element-shared"),
                    clip_id="clip-a",
                    primary="element-shared",
                ),
                _clip(
                    _video(element_id="element-shared", source_start=40),
                    clip_id="clip-b",
                    primary="element-shared",
                    start=120,
                ),
            ),
        )
    assert error.value.code is ErrorCode.DUPLICATE_ID


def test_track_get_clip_reports_missing_clip() -> None:
    track = Track("track-1", "V1", TrackKind.MEDIA, ())

    with pytest.raises(CoreError) as error:
        track.get_clip("clip-missing")

    assert error.value.code is ErrorCode.ENTITY_NOT_FOUND


# --------------------------------------------------------------------------
# Timeline graph
# --------------------------------------------------------------------------


def test_timeline_exposes_clips_lookups_and_caption_tracks() -> None:
    media = _media_clip(clip_id="clip-a", start=100)
    caption = Track(
        "track-s",
        "S1",
        TrackKind.CAPTION,
        caption=_caption(),
    )
    timeline = Timeline(
        "timeline-1",
        "Main",
        (
            Track(
                "track-1", "V1", TrackKind.MEDIA, (media,)
            ),
            caption,
        ),
    )

    assert [clip.id for clip in timeline.clips] == ["clip-a"]
    assert timeline.find_track_for_clip("clip-a").id == "track-1"
    assert timeline.get_clip("clip-a") is media
    assert timeline.get_element("clip-a-a").id == "clip-a-a"
    assert timeline.caption_tracks == (caption,)
    assert timeline.get_caption_cue("cue-1").text == "Hello"
    assert timeline.duration == _seconds(104)


def test_timeline_rejects_duplicate_track_and_clip_ids() -> None:
    with pytest.raises(CoreError) as error:
        Timeline(
            "timeline-1",
            "Main",
            (
                Track("track-1", "V1", TrackKind.MEDIA, ()),
                Track("track-1", "V2", TrackKind.MEDIA, ()),
            ),
        )
    assert error.value.code is ErrorCode.DUPLICATE_ID

    with pytest.raises(CoreError) as error:
        Timeline(
            "timeline-1",
            "Main",
            (
                Track(
                    "track-1",
                    "V1",
                    TrackKind.MEDIA,
                    (_media_clip(clip_id="clip-a", start=100),),
                ),
                Track(
                    "track-2",
                    "V2",
                    TrackKind.MEDIA,
                    (_media_clip(clip_id="clip-a", start=100),),
                ),
            ),
        )
    assert error.value.code is ErrorCode.DUPLICATE_ID


def test_timeline_rejects_element_id_colliding_with_a_clip_id() -> None:
    with pytest.raises(CoreError) as error:
        Timeline(
            "timeline-1",
            "Main",
            (
                Track(
                    "track-1",
                    "V1",
                    TrackKind.MEDIA,
                    (
                        _media_clip(clip_id="clip-a", start=100),
                        _clip(
                            _video(element_id="clip-a", source_start=40),
                            clip_id="clip-b",
                            primary="clip-a",
                            start=120,
                        ),
                    ),
                ),
            ),
        )

    assert error.value.code is ErrorCode.DUPLICATE_ID


def test_timeline_rejects_element_id_reused_across_tracks() -> None:
    with pytest.raises(CoreError) as error:
        Timeline(
            "timeline-1",
            "Main",
            (
                Track(
                    "track-1",
                    "V1",
                    TrackKind.MEDIA,
                    (
                        _clip(
                            _video(element_id="element-shared"),
                            clip_id="clip-a",
                            primary="element-shared",
                        ),
                    ),
                ),
                Track(
                    "track-2",
                    "V2",
                    TrackKind.MEDIA,
                    (
                        _clip(
                            _video(element_id="element-shared", source_start=40),
                            clip_id="clip-b",
                            primary="element-shared",
                            start=120,
                        ),
                    ),
                ),
            ),
        )

    assert error.value.code is ErrorCode.DUPLICATE_ID


def test_timeline_lookup_reports_missing_entities() -> None:
    timeline = Timeline("timeline-1", "Main", ())

    for lookup, argument in (
        (timeline.get_track, "track-missing"),
        (timeline.get_clip, "clip-missing"),
        (timeline.get_element, "element-missing"),
        (timeline.find_track_for_clip, "clip-missing"),
    ):
        with pytest.raises(CoreError) as error:
            lookup(argument)
        assert error.value.code is ErrorCode.ENTITY_NOT_FOUND


def test_main_media_track_validation() -> None:
    media = Track("track-1", "V1", TrackKind.MEDIA, ())
    caption = Track(
        "track-s", "S1", TrackKind.CAPTION, caption=_caption()
    )
    timeline = Timeline("timeline-1", "Main", (media, caption))

    timeline.validate_main_media_track_id(None)
    timeline.validate_main_media_track_id("track-1")

    with pytest.raises(CoreError) as error:
        timeline.validate_main_media_track_id("track-s")
    assert error.value.code is ErrorCode.INVALID_TRACK

    with pytest.raises(CoreError) as error:
        timeline.validate_main_media_track_id("track-missing")
    assert error.value.code is ErrorCode.ENTITY_NOT_FOUND


# --------------------------------------------------------------------------
# Track / Timeline documents
# --------------------------------------------------------------------------


def _timeline() -> Timeline:
    return Timeline(
        "timeline-1",
        "Main",
        (
            Track(
                "track-1",
                "V1",
                TrackKind.MEDIA,
                (_media_clip(clip_id="clip-a", start=100),),
            ),
            Track(
                "track-s",
                "S1",
                TrackKind.CAPTION,
                caption=_caption(),
            ),
        ),
    )


def test_timeline_document_round_trips() -> None:
    timeline = _timeline()

    document = timeline_document(timeline)
    restored = parse_timeline(document, "timeline")

    assert restored.id == timeline.id
    assert restored.name == timeline.name
    assert [track.id for track in restored.tracks] == ["track-1", "track-s"]
    assert [track.kind for track in restored.tracks] == [
        TrackKind.MEDIA,
        TrackKind.CAPTION,
    ]
    assert [clip.id for clip in restored.clips] == ["clip-a"]
    assert restored.tracks[1].caption_cues[0].text == "Hello"
    assert [element.id for element in restored.get_clip("clip-a").elements] == [
        "clip-a-v",
        "clip-a-a",
    ]
    assert restored.get_clip("clip-a").primary_element_id == "clip-a-v"


def test_documents_use_the_closed_v05_field_sets() -> None:
    timeline = _timeline()

    document = timeline_document(timeline)
    assert set(document) == set(TIMELINE_DOCUMENT_FIELDS)
    track = track_document(timeline.tracks[0])
    assert set(track) == set(TRACK_DOCUMENT_FIELDS)
    assert "av_clip_links" not in document
    assert "main_media_track_id" not in document
    assert track["kind"] == "media"


def test_track_document_rejects_legacy_kind_and_link_field() -> None:
    track = track_document(_timeline().tracks[0])

    legacy = dict(track)
    legacy["kind"] = "video"
    with pytest.raises(ProjectFormatError) as error:
        parse_track(legacy, "track")
    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD

    linked = dict(track)
    linked["av_clip_links"] = []
    with pytest.raises(ProjectFormatError) as error:
        parse_track(linked, "track")
    assert error.value.code is ProjectFormatErrorCode.UNKNOWN_FIELD


def test_timeline_document_rejects_legacy_link_field() -> None:
    document = timeline_document(_timeline())
    document["av_clip_links"] = []

    with pytest.raises(ProjectFormatError) as error:
        parse_timeline(document, "timeline")

    assert error.value.code is ProjectFormatErrorCode.UNKNOWN_FIELD


def test_track_document_rejects_retired_subtitle_kind() -> None:
    document = timeline_document(_timeline())
    media_track = document["tracks"][0]  # type: ignore[index]
    media_track["kind"] = "subtitle"

    with pytest.raises(ProjectFormatError) as error:
        parse_timeline(document, "timeline")

    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD


def test_caption_track_document_rejects_media_items() -> None:
    document = timeline_document(_timeline())
    caption_track = document["tracks"][1]  # type: ignore[index]
    caption_track["items"] = document["tracks"][0]["items"]  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as error:
        parse_timeline(document, "timeline")

    assert error.value.code is ProjectFormatErrorCode.MODEL_INVALID
    assert error.value.cause_code == "track_type_mismatch"


def test_track_document_rejects_caption_mute() -> None:
    document = timeline_document(_timeline())
    document["tracks"][1]["muted"] = True  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as error:
        parse_timeline(document, "timeline")

    assert error.value.code is ProjectFormatErrorCode.MODEL_INVALID
    assert error.value.cause_code == "invalid_track"


def test_track_document_requires_control_booleans() -> None:
    document = timeline_document(_timeline())
    del document["tracks"][0]["sync_locked"]  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as error:
        parse_timeline(document, "timeline")

    assert error.value.code is ProjectFormatErrorCode.MISSING_FIELD


def test_timeline_document_requires_metadata() -> None:
    document = timeline_document(_timeline())
    del document["metadata"]

    with pytest.raises(ProjectFormatError) as error:
        parse_timeline(document, "timeline")

    assert error.value.code is ProjectFormatErrorCode.MISSING_FIELD


def test_timeline_document_rejects_overlapping_clips_in_one_track() -> None:
    document = timeline_document(_timeline())
    items = document["tracks"][0]["items"]  # type: ignore[index]
    clone = dict(items[0])
    clone["id"] = "clip-b"
    clone["primary_element_id"] = "clip-b-v"
    clone["elements"] = [
        dict(element, id=element["id"].replace("clip-a", "clip-b"))
        for element in items[0]["elements"]
    ]
    items.append(clone)

    with pytest.raises(ProjectFormatError) as error:
        parse_timeline(document, "timeline")

    assert error.value.code is ProjectFormatErrorCode.MODEL_INVALID
    assert error.value.cause_code == "clip_overlap"


def test_parse_timeline_requires_a_timeline_mapping() -> None:
    with pytest.raises(ProjectFormatError) as error:
        parse_timeline([], "timeline")

    assert error.value.code is ProjectFormatErrorCode.INVALID_FIELD
