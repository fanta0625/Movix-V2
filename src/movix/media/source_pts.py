"""Source presentation time navigation and frame stepping algorithms.

Final production consumer: movix.app.SourcePlaybackCoordinator, movix.ui.qt
SourceMonitorPanel frame-step buttons, scrub timeline, and timecode presentation.
Next wiring gate: Source Monitor Qt consumer adapter/controller wiring and Upper Splitter integration.
Deletion condition: Only deleted or replaced if the Source Monitor architecture
and PTS timing model is superseded by an accepted ADR/Contract.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from fractions import Fraction

from movix.core import (
    AudioStream,
    FrameRate,
    Time,
    VideoFrameRateMode,
    VideoStream,
)


@dataclass(frozen=True, slots=True)
class SourceFrameStep:
    """Result of a frame step operation in source presentation time.

    Attributes:
        position: The resulting source presentation time.
        is_source_end: True if the navigator reached the explicit boundary
            state 'source end' (beyond the last presentation frame).
        frame_index: The 0-based presentation frame index if at a valid frame,
            or None if at the source end boundary.
    """

    position: Time
    is_source_end: bool
    frame_index: int | None

    def __post_init__(self) -> None:
        if not isinstance(self.position, Time):
            raise TypeError("position must be a Time instance")
        if not isinstance(self.is_source_end, bool):
            raise TypeError("is_source_end must be a bool")
        if self.frame_index is not None:
            if isinstance(self.frame_index, bool) or not isinstance(
                self.frame_index, int
            ):
                raise TypeError("frame_index must be an int or None")
            if self.frame_index < 0:
                raise ValueError("frame_index must be non-negative")
            if self.is_source_end:
                raise ValueError("frame_index must be None when is_source_end is True")
        elif not self.is_source_end:
            raise ValueError("frame_index cannot be None unless is_source_end is True")


class SourcePtsNavigator:
    """Navigate discrete frames in source presentation time for CFR and VFR media.

    Enforces OPEN-006 (Option A):
    - Navigates strictly in actual presentation PTS order.
    - Never synthesizes pseudo CFR frame numbers using Program edit rate.
    - Stepping Next from the last actual frame enters an explicit 'source end' state.
    - Stepping Previous from 'source end' returns to the last actual frame.
    - For audio-only streams or streams without video, Previous/Next frame is
      explicitly unavailable.
    - Respects presentation_offset as source_start.
    """

    def __init__(
        self,
        *,
        presentation_offset: Time,
        duration: Time,
        frame_times: tuple[Time, ...] = (),
        is_audio_only: bool = False,
    ) -> None:
        if not isinstance(presentation_offset, Time) or presentation_offset < Time.zero():
            raise ValueError("presentation_offset must be a non-negative Time")
        if not isinstance(duration, Time) or duration <= Time.zero():
            raise ValueError("duration must be a positive Time")
        if not isinstance(is_audio_only, bool):
            raise TypeError("is_audio_only must be a bool")

        self._presentation_offset = presentation_offset
        self._duration = duration
        self._source_start = presentation_offset
        self._source_end = presentation_offset + duration
        self._is_audio_only = is_audio_only

        if is_audio_only:
            self._frame_times: tuple[Time, ...] = ()
        else:
            validated: list[Time] = []
            previous: Time | None = None
            for index, time in enumerate(frame_times):
                if not isinstance(time, Time):
                    raise TypeError(f"frame_times[{index}] must be a Time instance")
                if time < presentation_offset:
                    raise ValueError(
                        f"frame_times[{index}] ({time}) cannot be earlier than "
                        f"presentation_offset ({presentation_offset})"
                    )
                if time > self._source_end:
                    raise ValueError(
                        f"frame_times[{index}] ({time}) cannot exceed "
                        f"source_end ({self._source_end})"
                    )
                if previous is not None and time <= previous:
                    raise ValueError(
                        f"frame_times must be strictly monotonically increasing; "
                        f"found {previous} followed by {time}"
                    )
                validated.append(time)
                previous = time
            self._frame_times = tuple(validated)

    @classmethod
    def from_cadence(
        cls,
        *,
        presentation_offset: Time,
        duration: Time,
        frame_times: tuple[Time, ...],
    ) -> SourcePtsNavigator:
        """Construct a navigator from explicit PTS cadence timestamps."""
        if not frame_times:
            raise ValueError("frame_times must contain at least one frame for video")
        return cls(
            presentation_offset=presentation_offset,
            duration=duration,
            frame_times=frame_times,
            is_audio_only=False,
        )

    @classmethod
    def from_video_stream(
        cls,
        stream: VideoStream,
        *,
        frame_times: tuple[Time, ...] | None = None,
    ) -> SourcePtsNavigator:
        """Construct a navigator from a Core VideoStream."""
        if not isinstance(stream, VideoStream):
            raise TypeError("stream must be a VideoStream")
        if stream.duration is None:
            raise ValueError("VideoStream duration must be known for navigation")

        if frame_times is not None:
            return cls.from_cadence(
                presentation_offset=stream.presentation_offset,
                duration=stream.duration,
                frame_times=frame_times,
            )

        if (
            stream.frame_rate_mode is VideoFrameRateMode.CONSTANT
            and stream.frame_rate is not None
        ):
            times: list[Time] = []
            rate = stream.frame_rate
            offset = stream.presentation_offset
            duration = stream.duration
            frame_index = 0
            while True:
                frame_time = offset + Time.frames(frame_index, rate)
                if frame_time >= offset + duration:
                    break
                times.append(frame_time)
                frame_index += 1
            if not times:
                times.append(offset)
            return cls.from_cadence(
                presentation_offset=offset,
                duration=duration,
                frame_times=tuple(times),
            )

        raise ValueError(
            "VFR or unknown-cadence VideoStream requires explicit frame_times"
        )

    @classmethod
    def from_audio_stream(cls, stream: AudioStream) -> SourcePtsNavigator:
        """Construct an audio-only navigator where frame stepping is unavailable."""
        if not isinstance(stream, AudioStream):
            raise TypeError("stream must be an AudioStream")
        if stream.duration is None:
            raise ValueError("AudioStream duration must be known")
        return cls(
            presentation_offset=stream.presentation_offset,
            duration=stream.duration,
            frame_times=(),
            is_audio_only=True,
        )

    @property
    def source_start(self) -> Time:
        return self._source_start

    @property
    def source_end(self) -> Time:
        return self._source_end

    @property
    def presentation_offset(self) -> Time:
        return self._presentation_offset

    @property
    def duration(self) -> Time:
        return self._duration

    @property
    def is_audio_only(self) -> bool:
        return self._is_audio_only

    @property
    def can_step(self) -> bool:
        return not self._is_audio_only and len(self._frame_times) > 0

    @property
    def frame_count(self) -> int:
        return len(self._frame_times)

    @property
    def frame_times(self) -> tuple[Time, ...]:
        return self._frame_times

    @property
    def first_frame_time(self) -> Time | None:
        return self._frame_times[0] if self._frame_times else None

    @property
    def last_frame_time(self) -> Time | None:
        return self._frame_times[-1] if self._frame_times else None

    def clamp(self, position: Time) -> Time:
        """Clamp a position to [source_start, source_end]."""
        if not isinstance(position, Time):
            raise TypeError("position must be a Time instance")
        if position < self._source_start:
            return self._source_start
        if position > self._source_end:
            return self._source_end
        return position

    def is_valid_position(self, position: Time) -> bool:
        if not isinstance(position, Time):
            return False
        return self._source_start <= position <= self._source_end

    def frame_time_at(self, index: int) -> Time:
        if not self.can_step:
            raise ValueError("No video frames available")
        if not (0 <= index < len(self._frame_times)):
            raise IndexError(f"Frame index {index} out of range [0, {len(self._frame_times)})")
        return self._frame_times[index]

    def frame_index_for_time(self, position: Time) -> int | None:
        """Find the 0-based frame index at or immediately preceding position."""
        if not self.can_step:
            return None
        clamped = self.clamp(position)
        if clamped >= self._source_end and self._frame_times[-1] < self._source_end:
            return None
        idx = bisect.bisect_right(self._frame_times, clamped) - 1
        return max(0, idx)

    def step_next(
        self,
        current_position: Time,
        *,
        at_end: bool = False,
    ) -> SourceFrameStep:
        """Navigate to the strictly next presentation frame or to source end."""
        if not self.can_step:
            raise ValueError(
                "Previous/Next frame navigation is unavailable for audio-only streams"
            )
        if not isinstance(current_position, Time):
            raise TypeError("current_position must be a Time instance")

        if at_end or current_position >= self._source_end:
            return SourceFrameStep(
                position=self._source_end,
                is_source_end=True,
                frame_index=None,
            )

        if current_position < self._frame_times[0]:
            return SourceFrameStep(
                position=self._frame_times[0],
                is_source_end=False,
                frame_index=0,
            )

        idx = bisect.bisect_right(self._frame_times, current_position)
        if idx < len(self._frame_times):
            return SourceFrameStep(
                position=self._frame_times[idx],
                is_source_end=False,
                frame_index=idx,
            )

        # Beyond last actual frame -> enters independent source end boundary
        return SourceFrameStep(
            position=self._source_end,
            is_source_end=True,
            frame_index=None,
        )

    def step_previous(
        self,
        current_position: Time,
        *,
        at_end: bool = False,
    ) -> SourceFrameStep:
        """Navigate to the strictly previous presentation frame from position or source end."""
        if not self.can_step:
            raise ValueError(
                "Previous/Next frame navigation is unavailable for audio-only streams"
            )
        if not isinstance(current_position, Time):
            raise TypeError("current_position must be a Time instance")

        if at_end or current_position >= self._source_end:
            # From source end, Previous returns to the last actual presentation frame
            last_idx = len(self._frame_times) - 1
            return SourceFrameStep(
                position=self._frame_times[last_idx],
                is_source_end=False,
                frame_index=last_idx,
            )

        idx = bisect.bisect_left(self._frame_times, current_position)
        prev_idx = idx - 1
        if prev_idx >= 0:
            return SourceFrameStep(
                position=self._frame_times[prev_idx],
                is_source_end=False,
                frame_index=prev_idx,
            )

        # Already at or before first frame -> clamps to first frame
        return SourceFrameStep(
            position=self._frame_times[0],
            is_source_end=False,
            frame_index=0,
        )


__all__ = [
    "SourceFrameStep",
    "SourcePtsNavigator",
]
