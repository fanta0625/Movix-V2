"""Atomic batch move primitive contract tests (TE-REQ-056 / TE-SC-007)."""

from __future__ import annotations

import pytest

from movix.core import (
    ClipMove,
    CoreError,
    ErrorCode,
    Time,
    TimeRange,
    TrackKind,
)
from tests.core.support import make_linked_av_scenario, make_scenario


def _insert_video(scenario, *, clip_id: str, track_id: str, at: Time) -> None:
    scenario.editor.insert_media_clip(
        clip_id=clip_id,
        track_id=track_id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=at,
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
    )


def _layout(editor) -> tuple[tuple[str, tuple[str, ...]], ...]:
    return tuple(
        (track.id, tuple(item.id for item in track.items))
        for track in editor.timeline.tracks
    )


def test_batch_move_accepts_final_layout_that_sequential_moves_reject() -> None:
    scenario = make_scenario()
    v2 = scenario.editor.add_track(name="V2", kind=TrackKind.VIDEO)
    v3 = scenario.editor.add_track(name="V3", kind=TrackKind.VIDEO)
    _insert_video(scenario, clip_id="clip-c1", track_id=scenario.video_track.id, at=Time.zero())
    _insert_video(scenario, clip_id="clip-c2", track_id=v2.id, at=Time.zero())

    # The premise: performing the same legal final layout sequentially fails
    # because c1 lands on V2 while c2 is still there.
    with pytest.raises(CoreError) as raised:
        scenario.editor.move("clip-c1", new_start=Time.zero(), target_track_id=v2.id)
    assert raised.value.code is ErrorCode.CLIP_OVERLAP
    assert _layout(scenario.editor)[0][1] == ("clip-c1",)

    moved = scenario.editor.move_clips(
        (
            ClipMove("clip-c1", Time.zero(), target_track_id=v3.id),
            ClipMove("clip-c2", Time.zero(), target_track_id=v2.id),
        )
    )
    assert tuple(item.id for item in moved) == ("clip-c1", "clip-c2")
    assert scenario.editor.timeline.get_track(scenario.video_track.id).items == ()
    assert tuple(
        item.id for item in scenario.editor.timeline.get_track(v2.id).items
    ) == ("clip-c2",)
    assert tuple(
        item.id for item in scenario.editor.timeline.get_track(v3.id).items
    ) == ("clip-c1",)


def test_batch_move_preserves_identity_and_source_mapping() -> None:
    scenario = make_scenario()
    v2 = scenario.editor.add_track(name="V2", kind=TrackKind.VIDEO)
    _insert_video(scenario, clip_id="clip-c1", track_id=scenario.video_track.id, at=Time.zero())
    before = scenario.editor.timeline.get_item("clip-c1")

    (moved,) = scenario.editor.move_clips(
        (ClipMove("clip-c1", Time.seconds(1), target_track_id=v2.id),)
    )

    assert moved.id == before.id
    assert moved.source_range == before.source_range
    assert moved.timeline_range == TimeRange(Time.seconds(1), Time.seconds(2))


def test_batch_move_requires_linked_members_together() -> None:
    scenario = make_linked_av_scenario()
    before = _layout(scenario.editor)

    with pytest.raises(CoreError) as raised:
        scenario.editor.move_clips(
            (ClipMove("clip-video-left", Time.seconds(1)),)
        )
    assert raised.value.code is ErrorCode.LINKED_EDIT_REQUIRED
    assert _layout(scenario.editor) == before


def test_batch_move_moves_linked_pair_to_separate_tracks() -> None:
    scenario = make_linked_av_scenario()
    v2 = scenario.editor.add_track(name="V2", kind=TrackKind.VIDEO)
    a2 = scenario.editor.add_track(name="A2", kind=TrackKind.AUDIO)

    video, audio = scenario.editor.move_clips(
        (
            ClipMove("clip-video-left", Time.seconds(1), target_track_id=v2.id),
            ClipMove("clip-audio-left", Time.seconds(1), target_track_id=a2.id),
        )
    )

    assert video.timeline_range == audio.timeline_range
    assert video.timeline_range == TimeRange(Time.seconds(1), Time.seconds(4))
    assert scenario.editor.timeline.get_track(v2.id).items[0].id == "clip-video-left"
    assert scenario.editor.timeline.get_track(a2.id).items[0].id == "clip-audio-left"
    assert scenario.editor.timeline.find_av_clip_link_for_clip(
        "clip-video-left"
    ) is not None


def test_batch_move_rejects_negative_start_atomically() -> None:
    scenario = make_scenario()
    _insert_video(scenario, clip_id="clip-c1", track_id=scenario.video_track.id, at=Time.zero())
    before = _layout(scenario.editor)

    with pytest.raises(CoreError) as raised:
        scenario.editor.move_clips((ClipMove("clip-c1", Time.seconds(-1)),))
    assert raised.value.code is ErrorCode.INVALID_TIME
    assert _layout(scenario.editor) == before


def test_batch_move_rejects_incompatible_track_atomically() -> None:
    scenario = make_scenario()
    _insert_video(scenario, clip_id="clip-c1", track_id=scenario.video_track.id, at=Time.zero())
    before = _layout(scenario.editor)

    with pytest.raises(CoreError) as raised:
        scenario.editor.move_clips(
            (
                ClipMove(
                    "clip-c1",
                    Time.zero(),
                    target_track_id=scenario.audio_track.id,
                ),
            )
        )
    assert raised.value.code is ErrorCode.TRACK_TYPE_MISMATCH
    assert _layout(scenario.editor) == before


def test_batch_move_rejects_final_state_collision_atomically() -> None:
    scenario = make_scenario()
    _insert_video(scenario, clip_id="clip-c1", track_id=scenario.video_track.id, at=Time.zero())
    _insert_video(scenario, clip_id="clip-c2", track_id=scenario.video_track.id, at=Time.seconds(3))
    before = _layout(scenario.editor)

    with pytest.raises(CoreError) as raised:
        scenario.editor.move_clips(
            (
                ClipMove("clip-c1", Time.seconds(3)),
                ClipMove("clip-c2", Time.seconds(3)),
            )
        )
    assert raised.value.code is ErrorCode.CLIP_OVERLAP
    assert _layout(scenario.editor) == before


def test_batch_move_requires_unique_and_non_empty_moves() -> None:
    scenario = make_scenario()
    _insert_video(scenario, clip_id="clip-c1", track_id=scenario.video_track.id, at=Time.zero())

    with pytest.raises(CoreError) as empty:
        scenario.editor.move_clips(())
    assert empty.value.code is ErrorCode.INVALID_CLIP

    with pytest.raises(CoreError) as duplicate:
        scenario.editor.move_clips(
            (
                ClipMove("clip-c1", Time.zero()),
                ClipMove("clip-c1", Time.seconds(1)),
            )
        )
    assert duplicate.value.code is ErrorCode.DUPLICATE_ID


def test_batch_move_rejects_negative_start_for_every_member() -> None:
    scenario = make_scenario()
    _insert_video(scenario, clip_id="clip-c1", track_id=scenario.video_track.id, at=Time.seconds(1))
    _insert_video(scenario, clip_id="clip-c2", track_id=scenario.video_track.id, at=Time.seconds(4))

    # c2 followed by the same delta would cross zero even though c1 stays legal.
    with pytest.raises(CoreError) as raised:
        scenario.editor.move_clips(
            (
                ClipMove("clip-c1", Time.seconds(2)),
                ClipMove("clip-c2", Time.seconds(-1)),
            )
        )
    assert raised.value.code is ErrorCode.INVALID_TIME
