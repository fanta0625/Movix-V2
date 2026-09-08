"""Tests for Source presentation time navigation and frame stepping."""

from fractions import Fraction
import pytest

from movix.core import (
    AudioStream,
    FrameRate,
    Time,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.media.source_pts import SourceFrameStep, SourcePtsNavigator


def test_source_frame_step_validation() -> None:
    # Valid normal frame step
    step = SourceFrameStep(position=Time(1, 30), is_source_end=False, frame_index=1)
    assert step.position == Time(1, 30)
    assert not step.is_source_end
    assert step.frame_index == 1

    # Valid source end boundary step
    end_step = SourceFrameStep(position=Time(1, 1), is_source_end=True, frame_index=None)
    assert end_step.is_source_end
    assert end_step.frame_index is None

    # Invalid: non-Time position
    with pytest.raises(TypeError, match="position must be a Time"):
        SourceFrameStep(position=1.5, is_source_end=False, frame_index=0)  # type: ignore

    # Invalid: non-bool is_source_end
    with pytest.raises(TypeError, match="is_source_end must be a bool"):
        SourceFrameStep(position=Time.zero(), is_source_end="yes", frame_index=0)  # type: ignore

    # Invalid: source_end=True but frame_index is set
    with pytest.raises(ValueError, match="frame_index must be None when is_source_end is True"):
        SourceFrameStep(position=Time(1, 1), is_source_end=True, frame_index=2)

    # Invalid: source_end=False but frame_index is None
    with pytest.raises(ValueError, match="frame_index cannot be None unless is_source_end is True"):
        SourceFrameStep(position=Time(1, 1), is_source_end=False, frame_index=None)

    # Invalid: negative frame_index
    with pytest.raises(ValueError, match="frame_index must be non-negative"):
        SourceFrameStep(position=Time.zero(), is_source_end=False, frame_index=-1)


def test_source_pts_navigator_cfr_cadence() -> None:
    # 30 fps CFR video, duration 1 sec (30 frames, 0 to 29)
    stream = VideoStream(
        id="video-stream-1",
        duration=Time(1, 1),
        presentation_offset=Time.zero(),
        frame_rate_mode=VideoFrameRateMode.CONSTANT,
        frame_rate=FrameRate(30, 1),
        display_transform=VideoDisplayTransform(),
    )
    navigator = SourcePtsNavigator.from_video_stream(stream)

    assert navigator.can_step
    assert not navigator.is_audio_only
    assert navigator.frame_count == 30
    assert navigator.source_start == Time.zero()
    assert navigator.source_end == Time(1, 1)
    assert navigator.first_frame_time == Time.zero()
    assert navigator.last_frame_time == Time(29, 30)

    # Step next from frame 0
    step1 = navigator.step_next(Time.zero())
    assert step1.position == Time(1, 30)
    assert not step1.is_source_end
    assert step1.frame_index == 1

    # Step next from penultimate frame (frame 28)
    step29 = navigator.step_next(Time(28, 30))
    assert step29.position == Time(29, 30)
    assert not step29.is_source_end
    assert step29.frame_index == 29

    # Step next from last actual frame (frame 29) -> enters source end!
    step_end = navigator.step_next(Time(29, 30))
    assert step_end.position == Time(1, 1)
    assert step_end.is_source_end
    assert step_end.frame_index is None

    # Step next from source end stays at source end
    step_end2 = navigator.step_next(Time(1, 1), at_end=True)
    assert step_end2.is_source_end
    assert step_end2.position == Time(1, 1)

    # Step previous from source end returns to last actual frame (frame 29)!
    step_back = navigator.step_previous(Time(1, 1), at_end=True)
    assert not step_back.is_source_end
    assert step_back.position == Time(29, 30)
    assert step_back.frame_index == 29

    # Step previous from frame 1
    step_prev1 = navigator.step_previous(Time(1, 30))
    assert step_prev1.position == Time.zero()
    assert step_prev1.frame_index == 0

    # Step previous from frame 0 stays at frame 0
    step_prev0 = navigator.step_previous(Time.zero())
    assert step_prev0.position == Time.zero()
    assert step_prev0.frame_index == 0


def test_source_pts_navigator_with_presentation_offset() -> None:
    # Presentation offset of 2 seconds, duration 1 second (at 10 fps -> 10 frames)
    offset = Time(2, 1)
    duration = Time(1, 1)
    stream = VideoStream(
        id="video-stream-2",
        duration=duration,
        presentation_offset=offset,
        frame_rate_mode=VideoFrameRateMode.CONSTANT,
        frame_rate=FrameRate(10, 1),
        display_transform=VideoDisplayTransform(),
    )
    navigator = SourcePtsNavigator.from_video_stream(stream)

    assert navigator.source_start == offset
    assert navigator.source_end == offset + duration
    assert navigator.first_frame_time == offset
    assert navigator.last_frame_time == offset + Time(9, 10)

    # Step next from start
    step1 = navigator.step_next(offset)
    assert step1.position == offset + Time(1, 10)
    assert step1.frame_index == 1

    # Step next from last frame -> source end
    step_end = navigator.step_next(offset + Time(9, 10))
    assert step_end.is_source_end
    assert step_end.position == offset + duration

    # Step previous from source end
    step_prev = navigator.step_previous(offset + duration, at_end=True)
    assert not step_prev.is_source_end
    assert step_prev.position == offset + Time(9, 10)
    assert step_prev.frame_index == 9


def test_source_pts_navigator_vfr_cadence() -> None:
    # VFR stream with irregular PTS intervals
    offset = Time(0, 1)
    duration = Time(1, 1)
    vfr_times = (
        Time(0, 1),
        Time(1, 10),   # 100 ms
        Time(3, 10),   # 300 ms
        Time(45, 100), # 450 ms
        Time(8, 10),   # 800 ms
    )
    navigator = SourcePtsNavigator.from_cadence(
        presentation_offset=offset,
        duration=duration,
        frame_times=vfr_times,
    )

    assert navigator.frame_count == 5
    assert navigator.last_frame_time == Time(8, 10)

    # Sequential forward stepping through VFR frames
    s0 = navigator.step_next(Time(0, 1))
    assert s0.position == Time(1, 10)
    assert s0.frame_index == 1

    s1 = navigator.step_next(s0.position)
    assert s1.position == Time(3, 10)
    assert s1.frame_index == 2

    s2 = navigator.step_next(s1.position)
    assert s2.position == Time(45, 100)
    assert s2.frame_index == 3

    s3 = navigator.step_next(s2.position)
    assert s3.position == Time(8, 10)
    assert s3.frame_index == 4

    # From last VFR frame (800 ms) to source end (1000 ms)
    s4 = navigator.step_next(s3.position)
    assert s4.is_source_end
    assert s4.position == duration

    # From source end back to last VFR frame
    back = navigator.step_previous(duration, at_end=True)
    assert back.position == Time(8, 10)
    assert back.frame_index == 4


def test_source_pts_navigator_arbitrary_position_stepping() -> None:
    # Stepping when current position is between discrete frames (e.g. after a seek)
    frame_times = (Time(0, 1), Time(1, 2), Time(1, 1))
    duration = Time(3, 2)
    navigator = SourcePtsNavigator.from_cadence(
        presentation_offset=Time.zero(),
        duration=duration,
        frame_times=frame_times,
    )

    # Position at 250ms (between 0 and 500ms)
    mid_pos = Time(1, 4)
    next_step = navigator.step_next(mid_pos)
    assert next_step.position == Time(1, 2)
    assert next_step.frame_index == 1

    prev_step = navigator.step_previous(mid_pos)
    assert prev_step.position == Time(0, 1)
    assert prev_step.frame_index == 0

    # Position past last frame (1200ms, last frame at 1000ms, duration 1500ms)
    late_pos = Time(6, 5)
    next_late = navigator.step_next(late_pos)
    assert next_late.is_source_end
    assert next_late.position == duration

    prev_late = navigator.step_previous(late_pos)
    assert prev_late.position == Time(1, 1)
    assert prev_late.frame_index == 2


def test_source_pts_navigator_audio_only_stream() -> None:
    stream = AudioStream(
        id="audio-stream-1",
        duration=Time(10, 1),
        presentation_offset=Time(1, 1),
        sample_rate=48000,
    )
    navigator = SourcePtsNavigator.from_audio_stream(stream)

    assert navigator.is_audio_only
    assert not navigator.can_step
    assert navigator.frame_count == 0
    assert navigator.source_start == Time(1, 1)
    assert navigator.source_end == Time(11, 1)

    with pytest.raises(ValueError, match="unavailable for audio-only streams"):
        navigator.step_next(Time(1, 1))

    with pytest.raises(ValueError, match="unavailable for audio-only streams"):
        navigator.step_previous(Time(2, 1))


def test_source_pts_navigator_validation_rejections() -> None:
    # Invalid presentation_offset
    with pytest.raises(ValueError, match="presentation_offset"):
        SourcePtsNavigator(
            presentation_offset=Time(-1, 1),
            duration=Time(1, 1),
        )

    # Invalid duration
    with pytest.raises(ValueError, match="duration"):
        SourcePtsNavigator(
            presentation_offset=Time.zero(),
            duration=Time.zero(),
        )

    # Empty frame_times for video
    with pytest.raises(ValueError, match="frame_times must contain at least one frame"):
        SourcePtsNavigator.from_cadence(
            presentation_offset=Time.zero(),
            duration=Time(1, 1),
            frame_times=(),
        )

    # Non-monotonic frame_times
    with pytest.raises(ValueError, match="strictly monotonically increasing"):
        SourcePtsNavigator.from_cadence(
            presentation_offset=Time.zero(),
            duration=Time(2, 1),
            frame_times=(Time(0, 1), Time(1, 1), Time(1, 1)),
        )

    # Frame earlier than presentation_offset
    with pytest.raises(ValueError, match="earlier than presentation_offset"):
        SourcePtsNavigator.from_cadence(
            presentation_offset=Time(1, 1),
            duration=Time(2, 1),
            frame_times=(Time(0, 1), Time(1, 1)),
        )

    # Frame exceeding source_end
    with pytest.raises(ValueError, match="cannot exceed source_end"):
        SourcePtsNavigator.from_cadence(
            presentation_offset=Time.zero(),
            duration=Time(1, 1),
            frame_times=(Time(0, 1), Time(2, 1)),
        )

    # VFR stream without frame_times raises ValueError
    vfr_stream = VideoStream(
        id="video-vfr",
        duration=Time(1, 1),
        presentation_offset=Time.zero(),
        frame_rate_mode=VideoFrameRateMode.VARIABLE,
        frame_rate=None,
        display_transform=VideoDisplayTransform(),
    )
    with pytest.raises(ValueError, match="VFR or unknown-cadence VideoStream requires explicit frame_times"):
        SourcePtsNavigator.from_video_stream(vfr_stream)


def test_source_pts_navigator_lookup_and_clamping() -> None:
    frame_times = (Time(1, 1), Time(2, 1), Time(3, 1))
    navigator = SourcePtsNavigator.from_cadence(
        presentation_offset=Time(1, 1),
        duration=Time(3, 1),  # source_end = 4s
        frame_times=frame_times,
    )

    # clamp
    assert navigator.clamp(Time(0, 1)) == Time(1, 1)
    assert navigator.clamp(Time(2, 1)) == Time(2, 1)
    assert navigator.clamp(Time(5, 1)) == Time(4, 1)

    # is_valid_position
    assert not navigator.is_valid_position(Time(0, 1))
    assert navigator.is_valid_position(Time(1, 1))
    assert navigator.is_valid_position(Time(2, 1))
    assert navigator.is_valid_position(Time(4, 1))
    assert not navigator.is_valid_position(Time(5, 1))
    assert not navigator.is_valid_position("invalid")  # type: ignore

    # frame_time_at
    assert navigator.frame_time_at(0) == Time(1, 1)
    assert navigator.frame_time_at(1) == Time(2, 1)
    assert navigator.frame_time_at(2) == Time(3, 1)
    with pytest.raises(IndexError):
        navigator.frame_time_at(3)

    # frame_index_for_time
    assert navigator.frame_index_for_time(Time(1, 1)) == 0
    assert navigator.frame_index_for_time(Time(3, 2)) == 0
    assert navigator.frame_index_for_time(Time(2, 1)) == 1
    assert navigator.frame_index_for_time(Time(3, 1)) == 2
    assert navigator.frame_index_for_time(Time(7, 2)) == 2
    assert navigator.frame_index_for_time(Time(4, 1)) is None  # at source end

