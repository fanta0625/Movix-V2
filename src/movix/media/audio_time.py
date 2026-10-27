from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from movix.core import Time, TimeRange

from .errors import MediaError, _media_error


class AudioSampleFormat(str, Enum):
    UINT8 = "uint8"
    INT16 = "int16"
    INT32 = "int32"
    FLOAT32 = "float32"


@dataclass(frozen=True, slots=True)
class AudioOutputSpec:
    sample_rate: int
    channel_count: int
    sample_format: AudioSampleFormat

    def __post_init__(self) -> None:
        _validate_positive_rate(
            self.sample_rate,
            field="sample_rate",
            code="media_audio_output_spec_invalid",
        )
        if (
            isinstance(self.channel_count, bool)
            or not isinstance(self.channel_count, int)
            or self.channel_count not in (1, 2)
        ):
            raise _media_error(
                "media_audio_output_spec_invalid",
                "Audio output channel_count must be one or two",
                details={"channel_count": self.channel_count},
            )
        if not isinstance(self.sample_format, AudioSampleFormat):
            raise _media_error(
                "media_audio_output_spec_invalid",
                "Audio output sample_format must be an AudioSampleFormat",
                details={"sample_format": self.sample_format},
            )


@dataclass(frozen=True, slots=True)
class AudioSampleWindow:
    timeline_range: TimeRange
    source_range: TimeRange
    source_sample_rate: int
    output_spec: AudioOutputSpec
    source_start_sample: int
    source_end_sample: int
    output_start_frame: int
    output_end_frame: int
    speed: Fraction = Fraction(1)

    def __post_init__(self) -> None:
        _validate_mapping_ranges(
            self.timeline_range, self.source_range, self.speed
        )
        _validate_positive_rate(
            self.source_sample_rate,
            field="source_sample_rate",
            code="media_audio_sample_mapping_invalid",
        )
        if not isinstance(self.output_spec, AudioOutputSpec):
            raise _mapping_error(
                "output_spec must be an AudioOutputSpec",
                output_spec=self.output_spec,
            )

        indexes = {
            "source_start_sample": self.source_start_sample,
            "source_end_sample": self.source_end_sample,
            "output_start_frame": self.output_start_frame,
            "output_end_frame": self.output_end_frame,
        }
        for field, value in indexes.items():
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise _mapping_error(
                    "Audio sample window indexes must be non-negative integers",
                    field=field,
                    value=value,
                )

        expected = {
            "source_start_sample": audio_sample_index_at_or_after(
                self.source_range.start,
                self.source_sample_rate,
            ),
            "source_end_sample": audio_sample_index_at_or_after(
                self.source_range.end,
                self.source_sample_rate,
            ),
            "output_start_frame": audio_sample_index_at_or_after(
                self.timeline_range.start,
                self.output_spec.sample_rate,
            ),
            "output_end_frame": audio_sample_index_at_or_after(
                self.timeline_range.end,
                self.output_spec.sample_rate,
            ),
        }
        for field, expected_value in expected.items():
            actual_value = indexes[field]
            if actual_value != expected_value:
                raise _mapping_error(
                    "Audio sample window indexes must use the canonical ceil mapping",
                    field=field,
                    actual=actual_value,
                    expected=expected_value,
                )

    @property
    def source_sample_count(self) -> int:
        return self.source_end_sample - self.source_start_sample

    @property
    def output_frame_count(self) -> int:
        return self.output_end_frame - self.output_start_frame

    def timeline_time_for_output_frame(self, output_frame: int) -> Time:
        self._validate_output_frame(output_frame)
        return Time(output_frame, self.output_spec.sample_rate)

    def source_time_for_output_frame(self, output_frame: int) -> Time:
        timeline_time = self.timeline_time_for_output_frame(output_frame)
        return self.source_range.start + Time.seconds(
            (timeline_time - self.timeline_range.start).to_fraction()
            * self.speed
        )

    def physical_phase_time_for_output_frame(
        self,
        output_frame: int,
        *,
        physical_first_presentation_time: Time,
    ) -> Time:
        _validate_time(
            physical_first_presentation_time,
            field="physical_first_presentation_time",
        )
        return physical_first_presentation_time + self.source_time_for_output_frame(
            output_frame
        )

    def timeline_time_for_physical_time(
        self,
        physical_time: Time,
        *,
        physical_first_presentation_time: Time,
    ) -> Time:
        return map_audio_physical_time_to_timeline(
            physical_time=physical_time,
            physical_first_presentation_time=physical_first_presentation_time,
            timeline_range=self.timeline_range,
            source_range=self.source_range,
            speed=self.speed,
        )

    def _validate_output_frame(self, output_frame: int) -> None:
        if (
            isinstance(output_frame, bool)
            or not isinstance(output_frame, int)
            or not self.output_start_frame <= output_frame < self.output_end_frame
        ):
            raise _media_error(
                "media_audio_output_frame_out_of_range",
                "Output frame is outside the AudioSampleWindow",
                details={
                    "output_frame": output_frame,
                    "output_start_frame": self.output_start_frame,
                    "output_end_frame": self.output_end_frame,
                },
            )


def audio_sample_index_at_or_after(at: Time, sample_rate: int) -> int:
    """Return Q_R(at) = ceil(at * R) without float conversion."""
    _validate_time(at, field="at", require_non_negative=True)
    _validate_positive_rate(
        sample_rate,
        field="sample_rate",
        code="media_audio_sample_mapping_invalid",
    )
    position = at.to_fraction() * sample_rate
    return _ceil_fraction(position)


def resolve_audio_sample_window(
    *,
    timeline_range: TimeRange,
    source_range: TimeRange,
    source_sample_rate: int,
    output_spec: AudioOutputSpec,
    speed: Fraction = Fraction(1),
) -> AudioSampleWindow:
    """Resolve exact logical ranges to canonical source/output ownership indexes.

    ``speed`` is the exact constant speed of the owning Clip (``1`` for the
    identity mapping): the source window is then ``timeline.duration * speed``
    long and every output frame maps ``speed`` source seconds.
    """
    _validate_mapping_ranges(timeline_range, source_range, speed)
    _validate_positive_rate(
        source_sample_rate,
        field="source_sample_rate",
        code="media_audio_sample_mapping_invalid",
    )
    if not isinstance(output_spec, AudioOutputSpec):
        raise _mapping_error(
            "output_spec must be an AudioOutputSpec",
            output_spec=output_spec,
        )
    return AudioSampleWindow(
        timeline_range=timeline_range,
        source_range=source_range,
        source_sample_rate=source_sample_rate,
        output_spec=output_spec,
        speed=speed,
        source_start_sample=audio_sample_index_at_or_after(
            source_range.start,
            source_sample_rate,
        ),
        source_end_sample=audio_sample_index_at_or_after(
            source_range.end,
            source_sample_rate,
        ),
        output_start_frame=audio_sample_index_at_or_after(
            timeline_range.start,
            output_spec.sample_rate,
        ),
        output_end_frame=audio_sample_index_at_or_after(
            timeline_range.end,
            output_spec.sample_rate,
        ),
    )


def map_audio_physical_time_to_timeline(
    *,
    physical_time: Time,
    physical_first_presentation_time: Time,
    timeline_range: TimeRange,
    source_range: TimeRange,
    speed: Fraction = Fraction(1),
) -> Time:
    """Rebase a physical audio presentation time onto the Timeline phase."""
    _validate_time(physical_time, field="physical_time")
    _validate_time(
        physical_first_presentation_time,
        field="physical_first_presentation_time",
    )
    _validate_mapping_ranges(timeline_range, source_range, speed)
    return timeline_range.start + Time.seconds(
        (
            (physical_time - physical_first_presentation_time)
            - source_range.start
        ).to_fraction()
        / speed
    )


def _validate_mapping_ranges(
    timeline_range: object,
    source_range: object,
    speed: object = Fraction(1),
) -> None:
    if not isinstance(timeline_range, TimeRange):
        raise _mapping_error(
            "timeline_range must be a TimeRange",
            timeline_range=timeline_range,
        )
    if not isinstance(source_range, TimeRange):
        raise _mapping_error(
            "source_range must be a TimeRange",
            source_range=source_range,
        )
    if timeline_range.start < Time.zero() or source_range.start < Time.zero():
        raise _mapping_error(
            "Audio mapping ranges must start at non-negative times",
            timeline_start=timeline_range.start,
            source_start=source_range.start,
        )
    if not isinstance(speed, Fraction) or isinstance(speed, bool):
        raise _mapping_error(
            "Audio mapping speed must be an exact Fraction",
            speed=speed,
        )
    if speed <= 0:
        raise _mapping_error(
            "Audio mapping speed must be greater than zero",
            speed=speed,
        )
    expected = Time.seconds(timeline_range.duration.to_fraction() * speed)
    if expected != source_range.duration:
        raise _mapping_error(
            "Timeline and source ranges must match the mapping speed",
            timeline_duration=timeline_range.duration,
            source_duration=source_range.duration,
            speed=str(speed),
        )


def _validate_time(
    value: object,
    *,
    field: str,
    require_non_negative: bool = False,
) -> None:
    if not isinstance(value, Time):
        raise _mapping_error(
            "Audio time mapping values must be Time instances",
            field=field,
            value=value,
        )
    if require_non_negative and value < Time.zero():
        raise _mapping_error(
            "Audio sample boundaries must be non-negative",
            field=field,
            value=value,
        )


def _validate_positive_rate(value: object, *, field: str, code: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _media_error(
            code,
            "Audio sample rates must be positive integers",
            details={field: value},
        )


def _mapping_error(message: str, **details: object) -> MediaError:
    return _media_error(
        "media_audio_sample_mapping_invalid",
        message,
        details=details,
    )


def _ceil_fraction(value: Fraction) -> int:
    return -(-value.numerator // value.denominator)


__all__ = [
    "AudioOutputSpec",
    "AudioSampleFormat",
    "AudioSampleWindow",
    "audio_sample_index_at_or_after",
    "map_audio_physical_time_to_timeline",
    "resolve_audio_sample_window",
]
