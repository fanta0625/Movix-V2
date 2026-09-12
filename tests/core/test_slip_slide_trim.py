"""Core atomic slip and slide primitives (OPEN-043 P1 increment).

Covers ``slip_clip``/``slip_linked_av`` (source-window movement with an
unchanged Program position) and ``slide_clip``/``slide_linked_av`` (Program
movement absorbed by both adjacent Clips).  Every case asserts either the
exact final Timeline layout or a structured rejection with zero partial
mutation.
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
from tests.core.support import (
    make_linked_av_scenario,
    make_scenario,
)


# --------------------------------------------------------------------- helpers


@contextmanager
def _expect_error(expected_code: ErrorCode) -> Iterator[None]:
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
    track_id: str | None = None,
):
    return scenario.editor.insert_media_clip(
        clip_id=clip_id,
        track_id=track_id or scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=at,
        source_range=TimeRange(source_start, duration),
    )


def _insert_pair(scenario, *, prefix: str, at: Time, index: int):
    return scenario.editor.insert_linked_av_clips(
        video_track_id=scenario.video_track.id,
        audio_track_id=scenario.audio_track.id,
        asset_id=scenario.asset.id,
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=at,
        asset_source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        video_clip_id=f"{prefix}-v{index}",
        audio_clip_id=f"{prefix}-a{index}",
        link_id=f"{prefix}-link{index}",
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


def _source(scenario, clip_id: str) -> TimeRange:
    return scenario.editor.timeline.get_item(clip_id).source_range


def _range(scenario, clip_id: str) -> TimeRange:
    return scenario.editor.timeline.get_item(clip_id).timeline_range


# ------------------------------------------------------------------------ slip


class TestSlipSingle:
    def test_slip_shifts_source_window_only(self) -> None:
        scenario = make_scenario()
        _insert_video(
            scenario,
            clip_id="clip-a",
            at=Time.seconds(1),
            duration=Time.seconds(4),
            source_start=Time.seconds(5),
        )
        result = scenario.editor.slip_clip("clip-a", Time.seconds(1))
        assert result.slipped.source_range == TimeRange(
            Time.seconds(6), Time.seconds(4)
        )
        assert result.slipped.timeline_range == TimeRange(
            Time.seconds(1), Time.seconds(4)
        )
        assert _range(scenario, "clip-a") == TimeRange(
            Time.seconds(1), Time.seconds(4)
        )

    def test_slip_backwards_within_source_handle(self) -> None:
        scenario = make_scenario()
        _insert_video(
            scenario,
            clip_id="clip-a",
            at=Time.seconds(0),
            duration=Time.seconds(4),
            source_start=Time.seconds(5),
        )
        scenario.editor.slip_clip("clip-a", Time.seconds(-3))
        assert _source(scenario, "clip-a") == TimeRange(
            Time.seconds(2), Time.seconds(4)
        )
        assert _range(scenario, "clip-a") == TimeRange(
            Time.seconds(0), Time.seconds(4)
        )

    def test_slip_before_source_zero_rejects_without_mutation(self) -> None:
        scenario = make_scenario()
        _insert_video(
            scenario,
            clip_id="clip-a",
            at=Time.seconds(0),
            duration=Time.seconds(4),
            source_start=Time.seconds(1),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.SOURCE_OUT_OF_BOUNDS):
            scenario.editor.slip_clip("clip-a", Time.seconds(-2))
        assert _timeline_snapshot(scenario) == before

    def test_slip_past_source_end_rejects_without_mutation(self) -> None:
        scenario = make_scenario()
        _insert_video(
            scenario,
            clip_id="clip-a",
            at=Time.seconds(0),
            duration=Time.seconds(4),
            source_start=Time.seconds(15),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.SOURCE_OUT_OF_BOUNDS):
            scenario.editor.slip_clip("clip-a", Time.seconds(2))
        assert _timeline_snapshot(scenario) == before

    def test_slip_rejects_text_clip(self) -> None:
        scenario = make_scenario()
        scenario.editor.insert_text_clip(
            clip_id="clip-t",
            track_id=scenario.subtitle_track.id,
            timeline_range=TimeRange(Time.seconds(0), Time.seconds(2)),
            text="hello",
        )
        with _expect_error(ErrorCode.INVALID_CLIP):
            scenario.editor.slip_clip("clip-t", Time.seconds(1))

    def test_slip_rejects_linked_clip_via_single_primitive(self) -> None:
        scenario = make_linked_av_scenario()
        with _expect_error(ErrorCode.LINKED_EDIT_REQUIRED):
            scenario.editor.slip_clip("clip-video-left", Time.seconds(1))

    def test_slip_rejects_locked_track(self) -> None:
        scenario = make_scenario()
        _insert_video(
            scenario,
            clip_id="clip-a",
            at=Time.seconds(0),
            duration=Time.seconds(4),
            source_start=Time.seconds(5),
        )
        scenario.editor.set_track_lock(scenario.video_track.id, True)
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.TRACK_LOCKED):
            scenario.editor.slip_clip("clip-a", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before


class TestSlipLinked:
    def test_slip_linked_moves_both_source_windows(self) -> None:
        scenario = make_linked_av_scenario()
        video_before = _range(scenario, "clip-video-left")
        result = scenario.editor.slip_linked_av("link-left", Time.seconds(2))
        assert result.slipped.video.source_range == TimeRange(
            Time.seconds(3), Time.seconds(4)
        )
        assert result.slipped.audio.source_range == TimeRange(
            Time.seconds(4), Time.seconds(4)
        )
        assert result.slipped.video.timeline_range == video_before
        assert result.slipped.audio.timeline_range == video_before
        assert _range(scenario, "clip-video-left") == video_before
        assert _range(scenario, "clip-audio-left") == video_before

    def test_slip_linked_rejects_when_one_member_lacks_handle(self) -> None:
        # Default offsets: video source starts at 1s, audio at 2s.  A -2s slip
        # would push the video member negative; the pair must reject as one.
        scenario = make_linked_av_scenario()
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.SOURCE_OUT_OF_BOUNDS):
            scenario.editor.slip_linked_av("link-left", Time.seconds(-2))
        assert _timeline_snapshot(scenario) == before

    def test_slip_linked_rejects_locked_audio_track(self) -> None:
        scenario = make_linked_av_scenario()
        scenario.editor.set_track_lock(scenario.audio_track.id, True)
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.TRACK_LOCKED):
            scenario.editor.slip_linked_av("link-left", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before


# ----------------------------------------------------------------------- slide


def _make_three_clip_video():
    scenario = make_scenario()
    _insert_video(
        scenario,
        clip_id="clip-a",
        at=Time.seconds(0),
        duration=Time.seconds(4),
        source_start=Time.seconds(2),
    )
    _insert_video(
        scenario,
        clip_id="clip-b",
        at=Time.seconds(4),
        duration=Time.seconds(2),
        source_start=Time.seconds(8),
    )
    _insert_video(
        scenario,
        clip_id="clip-c",
        at=Time.seconds(6),
        duration=Time.seconds(3),
        source_start=Time.seconds(12),
    )
    return scenario


class TestSlideSingle:
    def test_slide_right_adjusts_both_neighbours(self) -> None:
        scenario = _make_three_clip_video()
        result = scenario.editor.slide_clip("clip-b", Time.seconds(1))
        assert result.moved.timeline_range == TimeRange(
            Time.seconds(5), Time.seconds(2)
        )
        assert result.left.timeline_range == TimeRange(
            Time.seconds(0), Time.seconds(5)
        )
        assert result.left.source_range == TimeRange(
            Time.seconds(2), Time.seconds(5)
        )
        assert result.right.timeline_range == TimeRange(
            Time.seconds(7), Time.seconds(2)
        )
        assert result.right.source_range == TimeRange(
            Time.seconds(13), Time.seconds(2)
        )
        assert _range(scenario, "clip-b") == TimeRange(
            Time.seconds(5), Time.seconds(2)
        )
        assert _source(scenario, "clip-b") == TimeRange(
            Time.seconds(8), Time.seconds(2)
        )

    def test_slide_left_adjusts_both_neighbours(self) -> None:
        scenario = _make_three_clip_video()
        scenario.editor.slide_clip("clip-b", Time.seconds(-1))
        assert _range(scenario, "clip-a") == TimeRange(
            Time.seconds(0), Time.seconds(3)
        )
        assert _range(scenario, "clip-b") == TimeRange(
            Time.seconds(3), Time.seconds(2)
        )
        assert _range(scenario, "clip-c") == TimeRange(
            Time.seconds(5), Time.seconds(4)
        )
        assert _source(scenario, "clip-c") == TimeRange(
            Time.seconds(11), Time.seconds(4)
        )

    def test_slide_preserves_program_end(self) -> None:
        scenario = _make_three_clip_video()
        before_end = scenario.editor.timeline.duration
        scenario.editor.slide_clip("clip-b", Time.seconds(1))
        assert scenario.editor.timeline.duration == before_end

    def test_slide_rejects_gap_on_left(self) -> None:
        scenario = make_scenario()
        _insert_video(
            scenario,
            clip_id="clip-a",
            at=Time.seconds(0),
            duration=Time.seconds(2),
            source_start=Time.seconds(2),
        )
        _insert_video(
            scenario,
            clip_id="clip-b",
            at=Time.seconds(3),
            duration=Time.seconds(2),
            source_start=Time.seconds(8),
        )
        _insert_video(
            scenario,
            clip_id="clip-c",
            at=Time.seconds(5),
            duration=Time.seconds(2),
            source_start=Time.seconds(12),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.slide_clip("clip-b", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before

    def test_slide_rejects_missing_right_neighbour(self) -> None:
        scenario = make_scenario()
        _insert_video(
            scenario,
            clip_id="clip-a",
            at=Time.seconds(0),
            duration=Time.seconds(2),
            source_start=Time.seconds(2),
        )
        _insert_video(
            scenario,
            clip_id="clip-b",
            at=Time.seconds(2),
            duration=Time.seconds(2),
            source_start=Time.seconds(8),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.slide_clip("clip-b", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before

    def test_slide_rejects_right_neighbour_minimum_frame(self) -> None:
        scenario = make_scenario()
        _insert_video(
            scenario,
            clip_id="clip-a",
            at=Time.seconds(0),
            duration=Time.seconds(4),
            source_start=Time.seconds(2),
        )
        _insert_video(
            scenario,
            clip_id="clip-b",
            at=Time.seconds(4),
            duration=Time.seconds(2),
            source_start=Time.seconds(8),
        )
        _insert_video(
            scenario,
            clip_id="clip-c",
            at=Time.seconds(6),
            duration=Time(1, 25),
            source_start=Time.seconds(12),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_TIME_RANGE):
            scenario.editor.slide_clip("clip-b", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before

    def test_slide_rejects_left_neighbour_source_handle(self) -> None:
        scenario = make_scenario()
        _insert_video(
            scenario,
            clip_id="clip-a",
            at=Time.seconds(0),
            duration=Time.seconds(4),
            source_start=Time.seconds(16),
        )
        _insert_video(
            scenario,
            clip_id="clip-b",
            at=Time.seconds(4),
            duration=Time.seconds(2),
            source_start=Time.seconds(8),
        )
        _insert_video(
            scenario,
            clip_id="clip-c",
            at=Time.seconds(6),
            duration=Time.seconds(3),
            source_start=Time.seconds(12),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.SOURCE_OUT_OF_BOUNDS):
            scenario.editor.slide_clip("clip-b", Time.seconds(2))
        assert _timeline_snapshot(scenario) == before

    def test_slide_rejects_locked_primary_track(self) -> None:
        scenario = _make_three_clip_video()
        scenario.editor.set_track_lock(scenario.video_track.id, True)
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.TRACK_LOCKED):
            scenario.editor.slide_clip("clip-b", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before

    def test_slide_rejects_linked_neighbour_via_single_primitive(self) -> None:
        scenario = make_linked_av_scenario()
        # One unlinked Video Clip inserted on the shared Video Track after the
        # linked pair; sliding it would trim only the Video member of that pair.
        _insert_video(
            scenario,
            clip_id="clip-v-right",
            at=Time.seconds(4),
            duration=Time.seconds(2),
            source_start=Time.seconds(8),
        )
        _insert_video(
            scenario,
            clip_id="clip-v-far",
            at=Time.seconds(6),
            duration=Time.seconds(2),
            source_start=Time.seconds(12),
        )
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.INVALID_CLIP):
            scenario.editor.slide_clip("clip-v-right", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before


class TestSlideLinked:
    def test_slide_linked_adjusts_all_members(self) -> None:
        scenario = make_linked_av_scenario()
        _insert_pair(scenario, prefix="p2", at=Time.seconds(4), index=2)
        _insert_pair(scenario, prefix="p3", at=Time.seconds(8), index=3)
        result = scenario.editor.slide_linked_av("p2-link2", Time.seconds(1))
        assert result.moved.video.timeline_range == TimeRange(
            Time.seconds(5), Time.seconds(4)
        )
        assert result.moved.audio.timeline_range == TimeRange(
            Time.seconds(5), Time.seconds(4)
        )
        # The left neighbour pair is extended, the right neighbour pair trimmed.
        assert _range(scenario, "clip-video-left") == TimeRange(
            Time.seconds(0), Time.seconds(5)
        )
        assert _range(scenario, "clip-audio-left") == TimeRange(
            Time.seconds(0), Time.seconds(5)
        )
        assert _range(scenario, "p3-v3") == TimeRange(
            Time.seconds(9), Time.seconds(3)
        )
        assert _range(scenario, "p3-a3") == TimeRange(
            Time.seconds(9), Time.seconds(3)
        )

    def test_slide_linked_preserves_program_end(self) -> None:
        scenario = make_linked_av_scenario()
        _insert_pair(scenario, prefix="p2", at=Time.seconds(4), index=2)
        _insert_pair(scenario, prefix="p3", at=Time.seconds(8), index=3)
        before_end = scenario.editor.timeline.duration
        scenario.editor.slide_linked_av("p2-link2", Time.seconds(1))
        assert scenario.editor.timeline.duration == before_end

    def test_slide_linked_rejects_locked_audio_track(self) -> None:
        scenario = make_linked_av_scenario()
        _insert_pair(scenario, prefix="p2", at=Time.seconds(4), index=2)
        _insert_pair(scenario, prefix="p3", at=Time.seconds(8), index=3)
        scenario.editor.set_track_lock(scenario.audio_track.id, True)
        before = _timeline_snapshot(scenario)
        with _expect_error(ErrorCode.TRACK_LOCKED):
            scenario.editor.slide_linked_av("p2-link2", Time.seconds(1))
        assert _timeline_snapshot(scenario) == before
