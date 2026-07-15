from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from movix.core import Time, TimeRange
from movix.media import (
    AudioOutputSpec,
    AudioSampleFormat,
    AudioSampleWindow,
    MediaError,
    audio_sample_index_at_or_after,
    map_audio_physical_time_to_timeline,
    resolve_audio_sample_window,
)


def test_exact_ceil_quantization_for_30000_over_1001_boundary() -> None:
    boundary = Time(1001, 30000)

    assert audio_sample_index_at_or_after(boundary, 48_000) == 1602

    left = resolve_audio_sample_window(
        timeline_range=TimeRange(Time.zero(), boundary),
        source_range=TimeRange(Time.zero(), boundary),
        source_sample_rate=48_000,
        output_spec=_output_spec(48_000),
    )
    right = resolve_audio_sample_window(
        timeline_range=TimeRange(boundary, boundary),
        source_range=TimeRange(boundary, boundary),
        source_sample_rate=48_000,
        output_spec=_output_spec(48_000),
    )

    assert (left.output_start_frame, left.output_end_frame) == (0, 1602)
    assert left.output_end_frame == right.output_start_frame
    assert left.source_end_sample == right.source_start_sample
    assert left.timeline_range.end == right.timeline_range.start == boundary
    assert left.source_range.end == right.source_range.start == boundary


@pytest.mark.parametrize(
    ("source_rate", "output_rate", "expected_source", "expected_output"),
    [
        (44_100, 48_000, (12028, 29668), (6858, 26058)),
        (48_000, 44_100, (13091, 32291), (6300, 23940)),
    ],
)
def test_source_and_output_rates_have_independent_canonical_ranges(
    source_rate: int,
    output_rate: int,
    expected_source: tuple[int, int],
    expected_output: tuple[int, int],
) -> None:
    window = resolve_audio_sample_window(
        timeline_range=TimeRange(Time(1, 7), Time(2, 5)),
        source_range=TimeRange(Time(3, 11), Time(2, 5)),
        source_sample_rate=source_rate,
        output_spec=_output_spec(output_rate),
    )

    assert (window.source_start_sample, window.source_end_sample) == expected_source
    assert (window.output_start_frame, window.output_end_frame) == expected_output
    assert window.source_sample_count == expected_source[1] - expected_source[0]
    assert window.output_frame_count == expected_output[1] - expected_output[0]


def test_output_frame_keeps_fractional_source_and_physical_phase() -> None:
    window = resolve_audio_sample_window(
        timeline_range=TimeRange(Time(1, 7), Time(2, 5)),
        source_range=TimeRange(Time(3, 11), Time(2, 5)),
        source_sample_rate=44_100,
        output_spec=_output_spec(48_000),
    )
    output_frame = window.output_start_frame
    physical_first = Time(-5, 13)

    assert output_frame == 6858
    assert window.timeline_time_for_output_frame(output_frame) == Time(1143, 8000)
    assert window.source_time_for_output_frame(output_frame) == Time(
        168011, 616000
    )
    assert window.physical_phase_time_for_output_frame(
        output_frame,
        physical_first_presentation_time=physical_first,
    ) == physical_first + Time(168011, 616000)

    selected_source_sample_time = Time(
        window.source_start_sample,
        window.source_sample_rate,
    )
    assert selected_source_sample_time != window.source_time_for_output_frame(
        output_frame
    )


def test_physical_pts_rebases_to_exact_timeline_phase() -> None:
    timeline_range = TimeRange(Time(5, 17), Time(7, 19))
    source_range = TimeRange(Time(3, 11), Time(7, 19))
    physical_first = Time(-2, 13)
    delta = Time(1, 23)
    physical_time = physical_first + source_range.start + delta

    mapped = map_audio_physical_time_to_timeline(
        physical_time=physical_time,
        physical_first_presentation_time=physical_first,
        timeline_range=timeline_range,
        source_range=source_range,
    )

    assert mapped == timeline_range.start + delta


def test_adjacent_segments_share_indexes_and_continuous_source_phase() -> None:
    output_spec = _output_spec(48_000)
    physical_first = Time(5, 13)
    left = resolve_audio_sample_window(
        timeline_range=TimeRange(Time(1, 7), Time(2, 7)),
        source_range=TimeRange(Time(3, 11), Time(2, 7)),
        source_sample_rate=44_100,
        output_spec=output_spec,
    )
    right = resolve_audio_sample_window(
        timeline_range=TimeRange(Time(3, 7), Time(2, 7)),
        source_range=TimeRange(Time(43, 77), Time(2, 7)),
        source_sample_rate=44_100,
        output_spec=output_spec,
    )
    continuous = resolve_audio_sample_window(
        timeline_range=TimeRange(Time(1, 7), Time(4, 7)),
        source_range=TimeRange(Time(3, 11), Time(4, 7)),
        source_sample_rate=44_100,
        output_spec=output_spec,
    )

    boundary_frame = right.output_start_frame
    assert left.output_end_frame == boundary_frame
    assert left.source_end_sample == right.source_start_sample
    assert right.source_time_for_output_frame(
        boundary_frame
    ) == continuous.source_time_for_output_frame(boundary_frame)
    assert right.physical_phase_time_for_output_frame(
        boundary_frame,
        physical_first_presentation_time=physical_first,
    ) == continuous.physical_phase_time_for_output_frame(
        boundary_frame,
        physical_first_presentation_time=physical_first,
    )


@pytest.mark.parametrize(
    "call",
    [
        lambda: audio_sample_index_at_or_after(Time(-1, 10), 48_000),
        lambda: audio_sample_index_at_or_after(Time.zero(), 0),
        lambda: resolve_audio_sample_window(
            timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            source_sample_rate=48_000,
            output_spec=_output_spec(48_000),
        ),
    ],
)
def test_invalid_mapping_inputs_have_stable_media_error(call: object) -> None:
    with pytest.raises(MediaError) as raised:
        call()  # type: ignore[operator]
    assert raised.value.code == "media_audio_sample_mapping_invalid"


def test_output_spec_and_output_frame_validation_are_structured() -> None:
    with pytest.raises(MediaError) as bad_channels:
        AudioOutputSpec(48_000, 3, AudioSampleFormat.INT16)
    assert bad_channels.value.code == "media_audio_output_spec_invalid"

    window = resolve_audio_sample_window(
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        source_sample_rate=48_000,
        output_spec=_output_spec(48_000),
    )
    with pytest.raises(MediaError) as outside:
        window.source_time_for_output_frame(window.output_end_frame)
    assert outside.value.code == "media_audio_output_frame_out_of_range"


def test_audio_sample_values_are_immutable_and_constructor_is_canonical() -> None:
    window = resolve_audio_sample_window(
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        source_sample_rate=48_000,
        output_spec=_output_spec(48_000),
    )

    with pytest.raises(FrozenInstanceError):
        window.output_end_frame = 1  # type: ignore[misc]

    with pytest.raises(MediaError) as noncanonical:
        AudioSampleWindow(
            timeline_range=window.timeline_range,
            source_range=window.source_range,
            source_sample_rate=window.source_sample_rate,
            output_spec=window.output_spec,
            source_start_sample=window.source_start_sample,
            source_end_sample=window.source_end_sample,
            output_start_frame=window.output_start_frame,
            output_end_frame=window.output_end_frame - 1,
        )
    assert noncanonical.value.code == "media_audio_sample_mapping_invalid"


def _output_spec(sample_rate: int) -> AudioOutputSpec:
    return AudioOutputSpec(
        sample_rate=sample_rate,
        channel_count=2,
        sample_format=AudioSampleFormat.INT16,
    )
