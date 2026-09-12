"""Core atomic ripple and roll trim primitive tests.

Covers the atomic Core primitives introduced for P1 advanced trim (OPEN-043):
``ripple_trim_start``/``ripple_trim_end`` (single Clip and linked A/V) and
``roll_trim``/``roll_trim_linked_av``.  Every case asserts either an exact
final Timeline layout or a structured rejection with zero partial mutation.
"""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator

import pytest

from movix.core import (
    CoreError,
    ErrorCode,
    Time,
    TimeRange,
    TrackKind,
)
from tests.core.support import make_linked_av_scenario, make_scenario


# --------------------------------------------------------------------- helpers


@contextmanager
def _expect_error(
    expected_code: ErrorCode,
) -> Iterator[None]:
    with pytest.raises(CoreError) as raised:
        yield
    assert raised.value.code is expected_code, (
        f"expected {expected_code}, got {raised.value.code}: {raised.value}"
    )


def _insert_video(
    scenario,
    *,
    clip_id: str,
    at: Time,
    duration: Time,
    source_start: Time,
):
    return scenario.editor.insert_media_clip(
        clip_id=clip_id,
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=at,
        source_range=TimeRange(source_start, duration),
    )


def _track_state(scenario, track_id: str):
    track = scenario.editor.timeline.get_track(track_id)
    return tuple(
        (item.id, getattr(item, "source_range", None), item.timeline_range)
        for item in track.items
    )


def _timeline_snapshot(scenario):
    return {
        track.id: _track_state(scenario, track.id)
        for track in scenario.editor.timeline.tracks
    }


# ------------------------------------------------------------ ripple trim (single)


class TestRippleTrimSingle:
    def test_ripple_trim_end_inward_shifts_subsequent_left(self) -> None:
        scenario = make_scenario()
        left = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(0),
        )
        _insert_video(
            scenario, clip_id="clip-b", at=Time.seconds(4),
            duration=Time.seconds(3), source_start=Time.seconds(0),
        )
        result = scenario.editor.ripple_trim_end(
            left.id, Time.seconds(2), shift_track_ids=[scenario.video_track.id]
        )
        assert result.trimmed.timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(2)
        )
        track = scenario.editor.timeline.get_track(scenario.video_track.id)
        assert [i.id for i in track.items] == ["clip-a", "clip-b"]
        assert track.items[1].timeline_range == TimeRange(
            Time.seconds(2), Time.seconds(3)
        )
        assert track.items[1].source_range == TimeRange(
            Time.seconds(0), Time.seconds(3)
        )

    def test_ripple_trim_end_outward_shifts_subsequent_right(self) -> None:
        scenario = make_scenario()
        left = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(0),
        )
        _insert_video(
            scenario, clip_id="clip-b", at=Time.seconds(6),
            duration=Time.seconds(2), source_start=Time.seconds(0),
        )
        result = scenario.editor.ripple_trim_end(
            left.id, Time.seconds(5), shift_track_ids=[scenario.video_track.id]
        )
        assert result.trimmed.timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(5)
        )
        track = scenario.editor.timeline.get_track(scenario.video_track.id)
        assert track.items[1].timeline_range == TimeRange(
            Time.seconds(7), Time.seconds(2)
        )

    def test_ripple_trim_start_inward_shifts_subsequent_left(self) -> None:
        scenario = make_scenario()
        left = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(2),
        )
        _insert_video(
            scenario, clip_id="clip-b", at=Time.seconds(4),
            duration=Time.seconds(2), source_start=Time.seconds(0),
        )
        result = scenario.editor.ripple_trim_start(
            left.id, Time.seconds(1), shift_track_ids=[scenario.video_track.id]
        )
        # Head trim pins the Clip start and closes the head gap: tail and
        # downstream shift left by delta.
        assert result.trimmed.timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(3)
        )
        assert result.trimmed.source_range == TimeRange(
            Time.seconds(3), Time.seconds(3)
        )
        track = scenario.editor.timeline.get_track(scenario.video_track.id)
        assert track.items[1].timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )

    def test_ripple_trim_end_outward_within_source_handle(self) -> None:
        scenario = make_scenario()
        clip = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(1),
            duration=Time.seconds(2), source_start=Time.seconds(3),
        )
        result = scenario.editor.ripple_trim_end(
            clip.id, Time.seconds(5), shift_track_ids=[scenario.video_track.id]
        )
        assert result.trimmed.timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(4)
        )
        assert result.trimmed.source_range == TimeRange(
            Time.seconds(3), Time.seconds(4)
        )

    def test_ripple_trim_end_rejects_empty_immediately(self) -> None:
        scenario = make_scenario()
        clip = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(0),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.ripple_trim_end(
                clip.id, Time.seconds(0), shift_track_ids=[]
            )
        assert _timeline_snapshot(scenario) == before

    def test_ripple_trim_locked_shift_track_rejects_atomically(self) -> None:
        scenario = make_scenario()
        left = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(0),
        )
        v2 = scenario.editor.add_track(
            name="V2", kind=TrackKind.VIDEO, track_id="track-v2"
        )
        scenario.editor.insert_media_clip(
            clip_id="clip-v2", track_id=v2.id, asset_id=scenario.asset.id,
            stream_id="video-0", at=Time.seconds(5),
            source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        )
        scenario.editor.set_track_lock(v2.id, True)
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.TRACK_LOCKED):
            scenario.editor.ripple_trim_end(
                left.id, Time.seconds(2), shift_track_ids=[v2.id]
            )
        assert _timeline_snapshot(scenario) == before

    def test_ripple_trim_ignores_items_before_trimmed_end(self) -> None:
        scenario = make_scenario()
        first = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(3), source_start=Time.seconds(0),
        )
        _insert_video(
            scenario, clip_id="clip-b", at=Time.seconds(3),
            duration=Time.seconds(2), source_start=Time.seconds(0),
        )
        v2 = scenario.editor.add_track(
            name="V2", kind=TrackKind.VIDEO, track_id="track-v2"
        )
        scenario.editor.insert_media_clip(
            clip_id="clip-early", track_id=v2.id, asset_id=scenario.asset.id,
            stream_id="video-0", at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
        )
        scenario.editor.ripple_trim_end(
            first.id, Time.seconds(2), shift_track_ids=[v2.id]
        )
        v2_items = scenario.editor.timeline.get_track(v2.id).items
        assert v2_items[0].timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(1)
        )


# ------------------------------------------------------------ ripple trim (linked)


class TestRippleTrimLinkedAV:
    def _add_second_pair(self, scenario):
        scenario.editor.insert_linked_av_clips(
            video_track_id=scenario.video_track.id,
            audio_track_id=scenario.audio_track.id,
            asset_id=scenario.asset.id,
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.seconds(4),
            asset_source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
            video_clip_id="clip-video-right",
            audio_clip_id="clip-audio-right",
            link_id="link-right",
        )

    def test_ripple_trim_end_linked_pair_shifts_both_companions(self) -> None:
        scenario = make_linked_av_scenario()
        self._add_second_pair(scenario)
        result = scenario.editor.ripple_trim_linked_av_end(
            scenario.pair.link.id,
            Time.seconds(2),
            shift_track_ids=[scenario.video_track.id, scenario.audio_track.id],
        )
        assert result.trimmed.video.timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(2)
        )
        assert result.trimmed.audio.timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(2)
        )
        v_track = scenario.editor.timeline.get_track(scenario.video_track.id)
        a_track = scenario.editor.timeline.get_track(scenario.audio_track.id)
        assert v_track.items[1].timeline_range == TimeRange(
            Time.seconds(2), Time.seconds(4)
        )
        assert a_track.items[1].timeline_range == TimeRange(
            Time.seconds(2), Time.seconds(4)
        )

    def test_ripple_trim_end_linked_pair_locked_companion_rejects(self) -> None:
        scenario = make_linked_av_scenario()
        scenario.editor.set_track_lock(scenario.audio_track.id, True)
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.TRACK_LOCKED):
            scenario.editor.ripple_trim_linked_av_end(
                scenario.pair.link.id,
                Time.seconds(2),
                shift_track_ids=[scenario.video_track.id, scenario.audio_track.id],
            )
        assert _timeline_snapshot(scenario) == before

    def test_ripple_trim_start_linked_pair_keeps_common_range(self) -> None:
        scenario = make_linked_av_scenario()
        original_video_source = scenario.pair.video.source_range
        original_audio_source = scenario.pair.audio.source_range
        result = scenario.editor.ripple_trim_linked_av_start(
            scenario.pair.link.id,
            Time.seconds(1),
            shift_track_ids=[scenario.video_track.id, scenario.audio_track.id],
        )
        assert (
            result.trimmed.video.timeline_range
            == result.trimmed.audio.timeline_range
        )
        # Both members advance their source in-point by the same delta while
        # preserving their relative source offsets.
        assert result.trimmed.video.source_range.start == (
            original_video_source.start + Time.seconds(1)
        )
        assert result.trimmed.audio.source_range.start == (
            original_audio_source.start + Time.seconds(1)
        )
        assert result.trimmed.video.source_range.duration == original_video_source.duration - Time.seconds(1)
        assert result.trimmed.audio.source_range.duration == original_audio_source.duration - Time.seconds(1)

    def test_ripple_trim_end_linked_pair_keeps_both_links(self) -> None:
        scenario = make_linked_av_scenario()
        self._add_second_pair(scenario)
        scenario.editor.ripple_trim_linked_av_end(
            scenario.pair.link.id,
            Time.seconds(2),
            shift_track_ids=[scenario.video_track.id, scenario.audio_track.id],
        )
        links = scenario.editor.timeline.av_clip_links
        assert {link.id for link in links} == {"link-left", "link-right"}


# --------------------------------------------------------------------- roll trim


class TestRollTrimSingle:
    def _adjacent_pair(self, scenario):
        left = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(2),
        )
        right = _insert_video(
            scenario, clip_id="clip-b", at=Time.seconds(4),
            duration=Time.seconds(4), source_start=Time.seconds(2),
        )
        return left, right

    def test_roll_trim_positive_extends_left_trims_right(self) -> None:
        scenario = make_scenario()
        left, right = self._adjacent_pair(scenario)
        result = scenario.editor.roll_trim(left.id, right.id, Time.seconds(1))
        assert result.left.timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(5)
        )
        assert result.left.source_range == TimeRange(
            Time.seconds(2), Time.seconds(5)
        )
        assert result.right.timeline_range == TimeRange(
            Time.seconds(5), Time.seconds(3)
        )
        assert result.right.source_range == TimeRange(
            Time.seconds(3), Time.seconds(3)
        )

    def test_roll_trim_negative_trims_left_extends_right(self) -> None:
        scenario = make_scenario()
        left, right = self._adjacent_pair(scenario)
        result = scenario.editor.roll_trim(left.id, right.id, Time.seconds(-1))
        assert result.left.timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(3)
        )
        assert result.right.timeline_range == TimeRange(
            Time.seconds(3), Time.seconds(5)
        )
        assert result.right.source_range == TimeRange(
            Time.seconds(1), Time.seconds(5)
        )

    def test_roll_trim_preserves_total_duration(self) -> None:
        scenario = make_scenario()
        left, right = self._adjacent_pair(scenario)
        before_total = (
            left.timeline_range.duration + right.timeline_range.duration
        )
        scenario.editor.roll_trim(left.id, right.id, Time.seconds(1))
        track = scenario.editor.timeline.get_track(scenario.video_track.id)
        after_total = Time.zero()
        for item in track.items:
            after_total = after_total + item.timeline_range.duration
        assert after_total == before_total

    def test_roll_trim_moves_no_other_clip(self) -> None:
        scenario = make_scenario()
        left, right = self._adjacent_pair(scenario)
        v2 = scenario.editor.add_track(
            name="V2", kind=TrackKind.VIDEO, track_id="track-v2"
        )
        scenario.editor.insert_media_clip(
            clip_id="clip-v2", track_id=v2.id, asset_id=scenario.asset.id,
            stream_id="video-0", at=Time.seconds(10),
            source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        )
        scenario.editor.roll_trim(left.id, right.id, Time.seconds(1))
        v2_items = scenario.editor.timeline.get_track(v2.id).items
        assert v2_items[0].timeline_range == TimeRange(
            Time.seconds(10), Time.seconds(2)
        )

    def test_roll_trim_rejects_gap(self) -> None:
        scenario = make_scenario()
        left = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(2),
        )
        _insert_video(
            scenario, clip_id="clip-b", at=Time.seconds(5),
            duration=Time.seconds(4), source_start=Time.seconds(2),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.roll_trim(left.id, "clip-b", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before

    def test_roll_trim_rejects_left_becoming_empty(self) -> None:
        scenario = make_scenario()
        left, right = self._adjacent_pair(scenario)
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.roll_trim(left.id, right.id, Time.seconds(-4))
        assert _timeline_snapshot(scenario) == before

    def test_roll_trim_rejects_right_becoming_empty(self) -> None:
        scenario = make_scenario()
        left, right = self._adjacent_pair(scenario)
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.roll_trim(left.id, right.id, Time.seconds(4))
        assert _timeline_snapshot(scenario) == before

    def test_roll_trim_rejects_left_source_overflow(self) -> None:
        scenario = make_scenario()
        tight_left = scenario.editor.insert_media_clip(
            clip_id="clip-a", track_id=scenario.video_track.id,
            asset_id=scenario.asset.id, stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(17), Time.seconds(3)),
        )
        scenario.editor.insert_media_clip(
            clip_id="clip-b", track_id=scenario.video_track.id,
            asset_id=scenario.asset.id, stream_id="video-0",
            at=Time.seconds(3),
            source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.roll_trim(tight_left.id, "clip-b", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before

    def test_roll_trim_rejects_right_source_before_zero(self) -> None:
        scenario = make_scenario()
        left = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(0),
        )
        _insert_video(
            scenario, clip_id="clip-b", at=Time.seconds(4),
            duration=Time.seconds(4), source_start=Time.seconds(0),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.roll_trim(left.id, "clip-b", Time.seconds(-1))
        assert _timeline_snapshot(scenario) == before

    def test_roll_trim_rejects_cross_track(self) -> None:
        scenario = make_scenario()
        left = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(2),
        )
        v2 = scenario.editor.add_track(
            name="V2", kind=TrackKind.VIDEO, track_id="track-v2"
        )
        scenario.editor.insert_media_clip(
            clip_id="clip-b", track_id=v2.id, asset_id=scenario.asset.id,
            stream_id="video-0", at=Time.seconds(4),
            source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_CLIP):
            scenario.editor.roll_trim(left.id, "clip-b", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before

    def test_roll_trim_rejects_locked_track(self) -> None:
        scenario = make_scenario()
        left, right = self._adjacent_pair(scenario)
        scenario.editor.set_track_lock(scenario.video_track.id, True)
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.TRACK_LOCKED):
            scenario.editor.roll_trim(left.id, right.id, Time.seconds(1))
        assert _timeline_snapshot(scenario) == before


# ------------------------------------------------------------- roll trim (linked)


class TestRollTrimLinkedAV:
    def _add_second_pair(self, scenario):
        scenario.editor.insert_linked_av_clips(
            video_track_id=scenario.video_track.id,
            audio_track_id=scenario.audio_track.id,
            asset_id=scenario.asset.id,
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.seconds(4),
            asset_source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
            video_clip_id="clip-video-right",
            audio_clip_id="clip-audio-right",
            link_id="link-right",
        )

    def test_roll_trim_linked_av_adjusts_both_cut_points(self) -> None:
        scenario = make_linked_av_scenario()
        self._add_second_pair(scenario)
        result = scenario.editor.roll_trim_linked_av(
            scenario.pair.link.id, "link-right", Time.seconds(1)
        )
        assert result.left.video.timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(5)
        )
        assert result.left.audio.timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(5)
        )
        assert result.right.video.timeline_range == TimeRange(
            Time.seconds(5), Time.seconds(3)
        )
        assert result.right.audio.timeline_range == TimeRange(
            Time.seconds(5), Time.seconds(3)
        )
        assert result.left.video.timeline_range == result.left.audio.timeline_range
        assert result.right.video.timeline_range == result.right.audio.timeline_range

    def test_roll_trim_linked_av_locked_companion_rejects(self) -> None:
        scenario = make_linked_av_scenario()
        self._add_second_pair(scenario)
        scenario.editor.set_track_lock(scenario.audio_track.id, True)
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.TRACK_LOCKED):
            scenario.editor.roll_trim_linked_av(
                scenario.pair.link.id, "link-right", Time.seconds(1)
            )
        assert _timeline_snapshot(scenario) == before

    def test_roll_trim_linked_av_preserves_links(self) -> None:
        scenario = make_linked_av_scenario()
        self._add_second_pair(scenario)
        scenario.editor.roll_trim_linked_av(
            scenario.pair.link.id, "link-right", Time.seconds(1)
        )
        links = scenario.editor.timeline.av_clip_links
        assert {link.id for link in links} == {"link-left", "link-right"}

    def test_roll_trim_linked_av_rejects_missing_right_adjacency(self) -> None:
        scenario = make_linked_av_scenario()
        # second pair placed with a gap
        scenario.editor.insert_linked_av_clips(
            video_track_id=scenario.video_track.id,
            audio_track_id=scenario.audio_track.id,
            asset_id=scenario.asset.id,
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.seconds(5),
            asset_source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
            video_clip_id="clip-video-right",
            audio_clip_id="clip-audio-right",
            link_id="link-right",
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.roll_trim_linked_av(
                scenario.pair.link.id, "link-right", Time.seconds(1)
            )
        assert _timeline_snapshot(scenario) == before


# ------------------------------------------------------------ no-op / frame grid


class TestNoOpSemantics:
    def test_roll_trim_zero_delta_keeps_layout(self) -> None:
        scenario = make_scenario()
        left = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(2),
        )
        _insert_video(
            scenario, clip_id="clip-b", at=Time.seconds(4),
            duration=Time.seconds(4), source_start=Time.seconds(2),
        )
        before = _timeline_snapshot(scenario)
        result = scenario.editor.roll_trim(left.id, "clip-b", Time.zero())
        assert result.left.timeline_range == left.timeline_range
        assert _timeline_snapshot(scenario) == before

    def test_ripple_trim_end_zero_delta_keeps_layout(self) -> None:
        scenario = make_scenario()
        left = _insert_video(
            scenario, clip_id="clip-a", at=Time.seconds(0),
            duration=Time.seconds(4), source_start=Time.seconds(0),
        )
        _insert_video(
            scenario, clip_id="clip-b", at=Time.seconds(4),
            duration=Time.seconds(2), source_start=Time.seconds(0),
        )
        before = _timeline_snapshot(scenario)
        scenario.editor.ripple_trim_end(
            left.id, Time.seconds(4), shift_track_ids=[scenario.video_track.id]
        )
        assert _timeline_snapshot(scenario) == before
