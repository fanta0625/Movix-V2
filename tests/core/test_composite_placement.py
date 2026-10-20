"""Focused tests for composite Clip placement assembly (Workspace §29.8).

These tests own the corrected coordinate contract:

* ``PlacementComponent.asset_range`` is an **Asset presentation range**;
* the Clip container is the union of those ranges in that coordinate system;
* ``Element.source_range`` is **stream-local** (``asset_range.start -
  presentation_offset``), produced by the same conversion the existing
  ``TimelineEditor`` uses - verified here by cross-checking the linked A/V path
  on the same Asset, not only by comparing assembled numbers;
* ``Element.clip_range`` is the component's offset inside the container;
* Element identity is the placement instance identity, never ``stream_id``.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    Asset,
    AudioStream,
    ConformPolicy,
    CoreError,
    ErrorCode,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import (
    TrackKind,
    ElementKind,
    validate_clip_media_bindings,
)
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core._timeline import Timeline, Track
from tests.core.support import local_media_target, insert_av_clip

_EDIT_RATE = FrameRate(25)
# Streams deliberately have different, non-zero presentation offsets.
_VIDEO_OFFSET = Time.seconds(1)
_AUDIO_0_OFFSET = Time.seconds(2)
_AUDIO_1_OFFSET = Time.seconds(Fraction(5, 2))


def _asset() -> Asset:
    return Asset(
        "asset-1",
        "Camera",
        local_media_target("media/camera.mov"),
        (
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_VIDEO_OFFSET,
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(20),
                48000,
                presentation_offset=_AUDIO_0_OFFSET,
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(20),
                48000,
                presentation_offset=_AUDIO_1_OFFSET,
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )


def _asset_lookup() -> dict[str, Asset]:
    return {"asset-1": _asset()}


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _video(
    *,
    element_id: str = "element-v",
    start: str | int | Fraction = 3,
    duration: str | int | Fraction = 4,
) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "stream-v",
        ElementKind.VIDEO,
        TimeRange(_seconds(start), _seconds(duration)),
        presentation_offset=_VIDEO_OFFSET,
        stream_duration=Time.seconds(20),
    )


def _audio(
    *,
    element_id: str = "element-a1",
    stream_id: str = "stream-a1",
    start: str | int | Fraction = 3,
    duration: str | int | Fraction = 4,
    muted: bool = False,
) -> PlacementComponent:
    offset = _AUDIO_0_OFFSET if stream_id == "stream-a1" else _AUDIO_1_OFFSET
    return PlacementComponent(
        element_id,
        "asset-1",
        stream_id,
        ElementKind.AUDIO,
        TimeRange(_seconds(start), _seconds(duration)),
        presentation_offset=offset,
        stream_duration=Time.seconds(20),
        muted=muted,
    )


def _assemble(*components: PlacementComponent, at: Time | None = None):
    return assemble_clip(
        clip_id="clip-a",
        name="Shot",
        at=_seconds(100) if at is None else at,
        components=components,
    )


def _validate(clip) -> None:
    validate_clip_media_bindings(
        clip,
        timeline_id="timeline-1",
        edit_rate=_EDIT_RATE,
        assets=_asset_lookup(),
    )


def _project() -> Project:
    project = Project.create(
        name="Composite placement",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        streams=_asset().streams,
    )
    return project


# --------------------------------------------------------------------------
# Coordinate contract
# --------------------------------------------------------------------------


def test_shared_presentation_range_converts_per_stream() -> None:
    """Default single-stream path: one presentation range, different offsets."""
    clip = _assemble(_video(), _audio(element_id="element-a1"), _audio(
        element_id="element-a2", stream_id="stream-a2"
    ))
    _validate(clip)

    assert clip.timeline_range == TimeRange(_seconds(100), _seconds(4))
    video, a1, a2 = clip.elements
    # clip_range is the offset inside the container: identical because all
    # three components share one presentation span.
    for element in clip.elements:
        assert element.clip_range == TimeRange(_seconds(0), _seconds(4))
    # source_range is stream-local: the non-zero, per-stream presentation
    # offsets are subtracted, not written into the graph.
    assert video.source_range == TimeRange(_seconds(2), _seconds(4))
    assert a1.source_range == TimeRange(_seconds(1), _seconds(4))
    assert a2.source_range == TimeRange(_seconds(Fraction(1, 2)), _seconds(4))


def test_assembly_matches_the_existing_linked_av_conversion() -> None:
    """Cross-check against the owner of the conversion: TimelineEditor."""
    project = _project()
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="track-v1", name="V1", kind=TrackKind.MEDIA
    )
    audio_track = editor.add_track(
        track_id="track-a1", name="A1", kind=TrackKind.MEDIA
    )
    asset_range = TimeRange(_seconds(3), _seconds(4))

    linked = insert_av_clip(editor, 
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
        asset_id="asset-1",
        video_stream_id="stream-v",
        audio_stream_id="stream-a1",
        at=_seconds(100),
        asset_source_range=asset_range,
    )

    clip = _assemble(
        _video(),
        _audio(element_id="element-a1"),
        at=_seconds(100),
    )
    _validate(clip)

    assert clip.video_elements[0].source_range == (
        linked.clip.video_elements[0].source_range
    )
    assert clip.audio_elements[0].source_range == (
        linked.clip.audio_elements[0].source_range
    )
    # And the conversion is a real offset, not a coincidence of zero offsets.
    assert clip.video_elements[0].source_range.start == _seconds(2)
    assert clip.audio_elements[0].source_range.start == _seconds(1)


def test_per_stream_in_out_offsets_compute_one_union_container() -> None:
    clip = _assemble(
        _video(start=3, duration=4),
        _audio(element_id="element-a1", start=2, duration=3),
        _audio(element_id="element-a2", stream_id="stream-a2", start=Fraction(5, 2), duration=Fraction(7, 2)),
    )
    _validate(clip)

    # Union of [3,7), [2,5) and [2.5,6) in presentation coordinates.
    assert clip.timeline_range == TimeRange(_seconds(100), _seconds(5))
    video, a1, a2 = clip.elements
    assert video.clip_range == TimeRange(_seconds(1), _seconds(4))
    assert video.source_range == TimeRange(_seconds(2), _seconds(4))
    assert a1.clip_range == TimeRange(_seconds(0), _seconds(3))
    assert a1.source_range == TimeRange(_seconds(0), _seconds(3))
    assert a2.clip_range == TimeRange(_seconds(Fraction(1, 2)), _seconds(Fraction(7, 2)))
    assert a2.source_range == TimeRange(_seconds(0), _seconds(Fraction(7, 2)))


def test_delayed_and_short_audio_keep_their_own_local_offsets() -> None:
    clip = _assemble(
        _video(start=3, duration=4),
        _audio(
            element_id="element-a2",
            stream_id="stream-a2",
            start=Fraction(7, 2),
            duration=Fraction(5, 2),
        ),
    )
    _validate(clip)

    assert clip.timeline_range == TimeRange(_seconds(100), _seconds(4))
    audio = clip.audio_elements[0]
    assert audio.clip_range == TimeRange(_seconds(Fraction(1, 2)), _seconds(Fraction(5, 2)))
    # Asset [3.5s, 6s) minus this stream's 2.5s presentation offset.
    assert audio.source_range == TimeRange(_seconds(1), _seconds(Fraction(5, 2)))
    assert audio.clip_range.duration == audio.source_range.duration


def test_source_range_may_end_exactly_at_the_stream_tail() -> None:
    # audio-1 is available on [2s, 22s); [18s, 22s) is exactly its tail.
    clip = _assemble(
        _audio(element_id="element-a1", start=18, duration=4),
    )
    _validate(clip)

    assert clip.audio_elements[0].source_range == TimeRange(_seconds(16), _seconds(4))
    assert clip.timeline_range == TimeRange(_seconds(100), _seconds(4))


def test_source_range_beyond_the_stream_tail_is_rejected() -> None:
    with pytest.raises(CoreError) as error:
        _assemble(_audio(element_id="element-a1", start=18, duration=Fraction(9, 2)))

    assert error.value.code is ErrorCode.SOURCE_OUT_OF_BOUNDS


def test_range_before_the_stream_is_available_is_rejected() -> None:
    # stream-a2 is only available from 2.5s onward.
    with pytest.raises(CoreError) as error:
        _assemble(
            _audio(element_id="element-a2", stream_id="stream-a2", start=2, duration=2)
        )

    assert error.value.code is ErrorCode.SOURCE_OUT_OF_BOUNDS


def test_audio_only_container_needs_no_edit_rate_alignment() -> None:
    clip = _assemble(
        _audio(element_id="element-a1", start=3, duration=Fraction(7, 3)),
    )
    _validate(clip)

    assert clip.timeline_range.start == _seconds(100)
    assert clip.audio_elements[0].source_range.start == _seconds(1)


def test_unaligned_video_offset_inside_the_container_is_rejected() -> None:
    clip = _assemble(
        _video(start=3, duration=4),
        _audio(
            element_id="element-a2",
            stream_id="stream-a2",
            start=Fraction(5, 2),
            duration=Fraction(9, 2),
        ),
    )
    assert clip.video_elements[0].clip_range.start == _seconds(Fraction(1, 2))

    with pytest.raises(CoreError) as error:
        _validate(clip)

    assert error.value.code is ErrorCode.FRAME_MISALIGNED


# --------------------------------------------------------------------------
# Identity
# --------------------------------------------------------------------------


def test_element_id_is_the_placement_identity_not_the_stream_id() -> None:
    clip = _assemble(
        _video(element_id="element-1"),
        _audio(element_id="element-2"),
    )

    assert [element.id for element in clip.elements] == ["element-1", "element-2"]
    assert {element.stream_id for element in clip.elements} == {
        "stream-v",
        "stream-a1",
    }
    assert clip.primary_element_id == "element-1"


def test_primary_element_id_must_not_name_a_stream() -> None:
    """Explicit primary resolves Element identity, never media identity."""
    with pytest.raises(CoreError) as error:
        assemble_clip(
            clip_id="clip-a",
            name="Shot",
            at=_seconds(100),
            components=(_video(element_id="element-1"),),
            primary_element_id="stream-v",
        )

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_duplicate_element_ids_are_rejected_even_for_distinct_streams() -> None:
    with pytest.raises(CoreError) as error:
        _assemble(_video(element_id="element-x"), _audio(element_id="element-x"))

    assert error.value.code is ErrorCode.DUPLICATE_ID


def test_the_same_asset_can_be_placed_twice_with_distinct_identities() -> None:
    first = assemble_clip(
        clip_id="clip-1",
        name="Take 1",
        at=_seconds(100),
        components=(
            _video(element_id="element-1v"),
            _audio(element_id="element-1a"),
        ),
    )
    second = assemble_clip(
        clip_id="clip-2",
        name="Take 2",
        at=_seconds(104),
        components=(
            _video(element_id="element-2v"),
            _audio(element_id="element-2a"),
        ),
    )

    # Both placements are individually valid and share the same media facts.
    for clip in (first, second):
        _validate(clip)
    assert {
        element.asset_id for clip in (first, second) for element in clip.elements
    } == {"asset-1"}
    assert [element.id for element in first.elements] == [
        "element-1v",
        "element-1a",
    ]
    assert [element.id for element in second.elements] == [
        "element-2v",
        "element-2a",
    ]
    # The same mapping is preserved for both placements.
    assert first.video_elements[0].source_range == second.video_elements[0].source_range

    timeline = Timeline(
        "timeline-1",
        "Main",
        (
            Track(
                "track-1",
                "V1",
                TrackKind.MEDIA,
                (first, second),
            ),
        ),
    )
    assert [clip.id for clip in timeline.clips] == ["clip-1", "clip-2"]
    assert timeline.get_clip("clip-1").id != timeline.get_clip("clip-2").id
    assert len(
        {
            element.id
            for clip in timeline.clips
            for element in clip.elements
        }
    ) == 4


def test_two_placements_of_one_asset_may_not_overlap_in_a_track() -> None:
    first = assemble_clip(
        clip_id="clip-1",
        name="Take 1",
        at=_seconds(100),
        components=(_video(element_id="element-1v"),),
    )
    second = assemble_clip(
        clip_id="clip-2",
        name="Take 2",
        at=_seconds(101),
        components=(_video(element_id="element-2v"),),
    )

    with pytest.raises(CoreError) as error:
        Track(
            "track-1",
            "V1",
            TrackKind.MEDIA,
            (first, second),
        )

    assert error.value.code is ErrorCode.CLIP_OVERLAP


# --------------------------------------------------------------------------
# Component and container rules
# --------------------------------------------------------------------------


def test_component_order_is_preserved_and_drives_primary() -> None:
    clip = _assemble(
        _video(element_id="element-v"),
        _audio(element_id="element-a2", stream_id="stream-a2"),
        _audio(element_id="element-a1", stream_id="stream-a1"),
    )

    assert [element.id for element in clip.elements] == [
        "element-v",
        "element-a2",
        "element-a1",
    ]
    assert clip.primary_element_id == "element-v"
    assert len(clip.video_elements) == 1


def test_audio_only_placement_primary_is_the_first_audio() -> None:
    clip = _assemble(
        _audio(element_id="element-a2", stream_id="stream-a2"),
        _audio(element_id="element-a1", stream_id="stream-a1"),
    )

    assert clip.primary_element_id == "element-a2"
    assert clip.has_visual_elements is False
    assert {element.kind for element in clip.elements} == {ElementKind.AUDIO}


def test_empty_components_are_rejected() -> None:
    with pytest.raises(CoreError) as error:
        assemble_clip(
            clip_id="clip-a",
            name="Shot",
            at=_seconds(100),
            components=(),
        )

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_retired_subtitle_component_kind_is_rejected() -> None:
    assert tuple(kind.value for kind in ElementKind) == ("video", "audio")
    with pytest.raises(CoreError) as error:
        PlacementComponent(
            "element-s",
            "asset-1",
            "stream-s",
            "subtitle",  # type: ignore[arg-type]
            TimeRange(_seconds(0), _seconds(2)),
        )

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_video_component_may_not_be_muted() -> None:
    with pytest.raises(CoreError) as error:
        PlacementComponent(
            "element-v",
            "asset-1",
            "stream-v",
            ElementKind.VIDEO,
            TimeRange(_seconds(3), _seconds(4)),
            muted=True,
        )

    assert error.value.code is ErrorCode.INVALID_CLIP


def test_negative_record_time_is_rejected() -> None:
    with pytest.raises(CoreError) as error:
        _assemble(_video(), at=_seconds(-1))

    assert error.value.code is ErrorCode.INVALID_TIME


def test_audio_mute_is_carried_per_component() -> None:
    clip = _assemble(
        _audio(element_id="element-a1"),
        _audio(element_id="element-a2", stream_id="stream-a2", muted=True),
    )

    assert clip.audio_elements[0].muted is False
    assert clip.audio_elements[1].muted is True


def test_conform_defaults_to_none_and_is_carried() -> None:
    clip = _assemble(_video())
    assert clip.video_elements[0].conform is ConformPolicy.NONE
