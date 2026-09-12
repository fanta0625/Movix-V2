"""Atomic overwrite primitive contract tests (TE-REQ-054 / TE-SC-006 / TE-REQ-060)."""

from __future__ import annotations

import pytest

from movix.core import (
    CoreError,
    ErrorCode,
    Time,
    TimeRange,
    TrackKind,
    create_project_semantic_snapshot,
)
from tests.core.support import make_linked_av_scenario, make_scenario


def _layout(editor) -> tuple[tuple[str, tuple[str, ...]], ...]:
    return tuple(
        (track.id, tuple(item.id for item in track.items))
        for track in editor.timeline.tracks
    )


def test_overwrite_into_empty_sequence_places_clips() -> None:
    scenario = make_scenario()
    result = scenario.editor.overwrite_clips(
        at=Time.seconds(2),
        asset_id=scenario.asset.id,
        source_range=TimeRange(Time.zero(), Time.seconds(3)),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
        video_clip_id="new-v",
        audio_clip_id="new-a",
        link_id="new-link",
    )
    assert tuple(item.id for item in result) == ("new-v", "new-a")
    timeline = scenario.editor.timeline
    video = timeline.get_track("track-v1").items[0]
    audio = timeline.get_track("track-a1").items[0]
    assert video.timeline_range == TimeRange(Time.seconds(2), Time.seconds(3))
    assert audio.timeline_range == TimeRange(Time.seconds(2), Time.seconds(3))
    assert video.source_range == TimeRange(Time.zero(), Time.seconds(3))
    assert audio.source_range == TimeRange(Time.zero(), Time.seconds(3))
    assert len(timeline.av_clip_links) == 1
    assert timeline.get_item("new-v") is not None


def test_overwrite_replaces_only_intersecting_content_and_never_moves_the_rest() -> None:
    scenario = make_scenario()
    editor = scenario.editor
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
        clip_id="clip-a",
    )
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(4),
        source_range=TimeRange(Time.seconds(4), Time.seconds(4)),
        clip_id="clip-b",
    )
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(8),
        source_range=TimeRange(Time.seconds(8), Time.seconds(2)),
        clip_id="clip-c",
    )

    before_duration = editor.timeline.duration
    editor.overwrite_clips(
        at=Time.seconds(3),
        asset_id=scenario.asset.id,
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_track_id="track-v1",
        video_stream_id="video-0",
        video_clip_id="new-v",
    )

    items = editor.timeline.get_track("track-v1").items
    # clip-a is trimmed to [0, 3); new clip fills [3, 5); clip-b loses its
    # head and is trimmed to [5, 8) keeping its identity; clip-c is not moved.
    assert [item.id for item in items] == ["clip-a", "new-v", "clip-b", "clip-c"]
    assert items[0].timeline_range == TimeRange(Time.zero(), Time.seconds(3))
    assert items[0].source_range == TimeRange(Time.zero(), Time.seconds(3))
    assert items[1].timeline_range == TimeRange(Time.seconds(3), Time.seconds(2))
    assert items[2].timeline_range == TimeRange(Time.seconds(5), Time.seconds(3))
    assert items[2].source_range == TimeRange(Time.seconds(5), Time.seconds(3))
    assert items[3].timeline_range == TimeRange(Time.seconds(8), Time.seconds(2))
    assert editor.timeline.duration == before_duration


def test_overwrite_inside_one_clip_splits_left_and_right() -> None:
    scenario = make_scenario()
    editor = scenario.editor
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(10)),
        clip_id="clip-long",
    )
    editor.overwrite_clips(
        at=Time.seconds(2),
        asset_id=scenario.asset.id,
        source_range=TimeRange(Time.zero(), Time.seconds(3)),
        video_track_id="track-v1",
        video_stream_id="video-0",
        video_clip_id="new-v",
    )
    items = editor.timeline.get_track("track-v1").items
    assert [item.id for item in items] == ["clip-long", "new-v", items[2].id]
    left, inserted, right = items
    assert left.id == "clip-long"
    assert left.timeline_range == TimeRange(Time.zero(), Time.seconds(2))
    assert left.source_range == TimeRange(Time.zero(), Time.seconds(2))
    assert inserted.timeline_range == TimeRange(Time.seconds(2), Time.seconds(3))
    assert right.timeline_range == TimeRange(Time.seconds(5), Time.seconds(5))
    assert right.source_range == TimeRange(Time.seconds(5), Time.seconds(5))
    assert right.id != "clip-long"


def test_overwrite_covers_clip_start_keeps_right_piece_identity() -> None:
    scenario = make_scenario()
    editor = scenario.editor
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(5),
        source_range=TimeRange(Time.zero(), Time.seconds(5)),
        clip_id="clip-right",
    )
    editor.overwrite_clips(
        at=Time.seconds(3),
        asset_id=scenario.asset.id,
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
        video_track_id="track-v1",
        video_stream_id="video-0",
        video_clip_id="new-v",
    )
    items = editor.timeline.get_track("track-v1").items
    assert [item.id for item in items] == ["new-v", "clip-right"]
    assert items[1].timeline_range == TimeRange(Time.seconds(7), Time.seconds(3))
    assert items[1].source_range == TimeRange(Time.seconds(2), Time.seconds(3))


def test_overwrite_covers_clip_end_deletes_clip() -> None:
    scenario = make_scenario()
    editor = scenario.editor
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-doomed",
    )
    editor.overwrite_clips(
        at=Time.zero(),
        asset_id=scenario.asset.id,
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
        video_track_id="track-v1",
        video_stream_id="video-0",
        video_clip_id="new-v",
    )
    items = editor.timeline.get_track("track-v1").items
    assert [item.id for item in items] == ["new-v"]


def test_linked_pair_overwrite_creates_matching_right_link() -> None:
    scenario = make_linked_av_scenario()
    editor = scenario.editor
    # Linked pair occupies [0, 4) on V1/A1. Overwrite [1, 3) with 2s of media.
    editor.overwrite_clips(
        at=Time.seconds(1),
        asset_id=scenario.asset.id,
        source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
        video_clip_id="new-v",
        audio_clip_id="new-a",
        link_id="new-link",
    )
    timeline = editor.timeline
    video_items = timeline.get_track("track-v1").items
    audio_items = timeline.get_track("track-a1").items
    assert [item.id for item in video_items] == [
        "clip-video-left",
        "new-v",
        video_items[2].id,
    ]
    assert [item.id for item in audio_items] == [
        "clip-audio-left",
        "new-a",
        audio_items[2].id,
    ]
    # Left residue keeps the original link, the placed pair uses its explicit
    # link, and the right residue gets its own matching link: three total.
    assert len(timeline.av_clip_links) == 3
    left_link = timeline.get_av_clip_link("link-left")
    assert left_link.video_clip_id == "clip-video-left"
    assert left_link.audio_clip_id == "clip-audio-left"
    new_link = timeline.get_av_clip_link("new-link")
    assert new_link.video_clip_id == "new-v"
    assert new_link.audio_clip_id == "new-a"
    right_link = next(
        link
        for link in timeline.av_clip_links
        if link.id not in {"link-left", "new-link"}
    )
    assert timeline.get_item(right_link.video_clip_id).timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(1))
    )
    assert timeline.get_item(right_link.audio_clip_id).timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(1))
    )


def test_linked_companion_off_target_tracks_is_rejected_atomically() -> None:
    scenario = make_linked_av_scenario()
    editor = scenario.editor
    before = _layout(editor)
    # Overwrite only the video target; the linked audio companion cannot take part.
    with pytest.raises(CoreError) as raised:
        editor.overwrite_clips(
            at=Time.zero(),
            asset_id=scenario.asset.id,
            source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
            video_track_id="track-v1",
            video_stream_id="video-0",
            video_clip_id="new-v",
        )
    assert raised.value.code is ErrorCode.LINKED_EDIT_REQUIRED
    assert _layout(editor) == before


def test_locked_target_track_rejects_atomically() -> None:
    scenario = make_scenario()
    editor = scenario.editor
    editor.set_track_lock("track-v1", locked=True)
    before = _layout(editor)
    with pytest.raises(CoreError) as raised:
        editor.overwrite_clips(
            at=Time.zero(),
            asset_id=scenario.asset.id,
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            video_track_id="track-v1",
            video_stream_id="video-0",
        )
    assert raised.value.code is ErrorCode.TRACK_LOCKED
    assert _layout(editor) == before


def test_overwrite_rejects_frame_misaligned_record_time() -> None:
    scenario = make_scenario()
    editor = scenario.editor
    before = _layout(editor)
    with pytest.raises(CoreError) as raised:
        editor.overwrite_clips(
            at=Time(1, 1000),
            asset_id=scenario.asset.id,
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            video_track_id="track-v1",
            video_stream_id="video-0",
        )
    assert raised.value.code is ErrorCode.FRAME_MISALIGNED
    assert _layout(editor) == before


def test_overwrite_rejects_source_out_of_bounds_atomically() -> None:
    scenario = make_scenario()
    editor = scenario.editor
    before = _layout(editor)
    with pytest.raises(CoreError) as raised:
        editor.overwrite_clips(
            at=Time.zero(),
            asset_id=scenario.asset.id,
            source_range=TimeRange(Time.seconds(19), Time.seconds(5)),
            video_track_id="track-v1",
            video_stream_id="video-0",
        )
    assert raised.value.code is ErrorCode.SOURCE_OUT_OF_BOUNDS
    assert _layout(editor) == before


def test_overwrite_audio_only_does_not_touch_video_track() -> None:
    scenario = make_scenario()
    editor = scenario.editor
    editor.insert_media_clip(
        track_id="track-a1",
        asset_id=scenario.asset.id,
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(6)),
        clip_id="clip-audio",
    )
    editor.overwrite_clips(
        at=Time.seconds(2),
        asset_id=scenario.asset.id,
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
        audio_clip_id="new-a",
    )
    items = editor.timeline.get_track("track-a1").items
    assert [item.id for item in items] == ["clip-audio", "new-a", items[2].id]
    assert items[0].timeline_range == TimeRange(Time.zero(), Time.seconds(2))
    assert items[1].timeline_range == TimeRange(Time.seconds(2), Time.seconds(2))
    assert items[2].timeline_range == TimeRange(Time.seconds(4), Time.seconds(2))
    assert editor.timeline.get_track("track-v1").items == ()


@pytest.mark.parametrize(
    "component_kwargs",
    (
        {},
        {"video_track_id": "track-v1"},
        {"video_stream_id": "video-0"},
        {"audio_track_id": "track-a1"},
        {"audio_stream_id": "audio-0"},
    ),
)
def test_overwrite_rejects_invalid_component_combinations(
    component_kwargs: dict[str, object],
) -> None:
    scenario = make_scenario()
    before = create_project_semantic_snapshot(scenario.project)

    with pytest.raises(CoreError) as raised:
        scenario.editor.overwrite_clips(
            at=Time.zero(),
            asset_id=scenario.asset.id,
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            **component_kwargs,  # type: ignore[arg-type]
        )

    assert raised.value.code is ErrorCode.INVALID_OPERATION
    assert raised.value.message
    assert create_project_semantic_snapshot(scenario.project) == before
