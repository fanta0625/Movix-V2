from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import Time, TimeRange, TrackKind
from movix.app import (
    PreviewAudioSilenceReason,
    ResolvedPreviewAudioContent,
    ResolvedPreviewAudioMix,
    ResolvedPreviewAudioSilence,
    ResolvedPreviewOutsideTimeline,
    has_future_preview_audio,
    resolve_preview_audio_at,
)
from movix.program import ProgramEvaluationSuccess, evaluate_full_program

from tests.program._evaluation_support import (
    add_asset,
    add_track,
    insert_audio,
    make_correlation,
    make_project,
)


def _program(project: object) -> ProgramEvaluationSuccess:
    result = evaluate_full_program(
        project,
        correlation=make_correlation(project),  # type: ignore[arg-type]
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def test_preview_resolves_one_independent_audio_contribution_without_link_fields() -> None:
    project = make_project()
    add_asset(project, asset_id="audio", audio_id="stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="stream",
        clip_id="clip",
        at=Time.zero(),
        duration=Time.seconds(2),
        source_start=Time.seconds(4),
    )
    program = _program(project)

    result = resolve_preview_audio_at(program, Time(1, 2))
    assert isinstance(result, ResolvedPreviewAudioContent)
    assert result.track_id == "a1"
    assert result.clip_id == "clip"
    assert result.source_range.start == Time(9, 2)
    assert result.source_sample_rate == 48_000
    assert result.physical_first_presentation_time == Time.zero()
    for name in (
        "link_id",
        "linked_video_stream_id",
        "linked_video_binding",
        "linked_video_presentation_offset",
    ):
        assert not hasattr(result, name)
    assert has_future_preview_audio(program)


def test_preview_zero_contribution_is_canonical_silence_and_outside_is_distinct() -> None:
    project = make_project()
    add_asset(project, asset_id="audio", audio_id="stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="stream",
        clip_id="clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )
    program = _program(project)

    gap = resolve_preview_audio_at(program, Time(1, 2))
    outside = resolve_preview_audio_at(program, Time.seconds(2))
    assert isinstance(gap, ResolvedPreviewAudioSilence)
    assert gap.reason is PreviewAudioSilenceReason.CANONICAL_SILENCE
    assert isinstance(outside, ResolvedPreviewOutsideTimeline)


def test_preview_projection_resolves_ordered_multi_contribution_mix() -> None:
    project = make_project()
    add_asset(project, asset_id="first", audio_id="first-stream")
    add_asset(project, asset_id="second", audio_id="second-stream")
    add_track(project, "a1", TrackKind.MEDIA)
    add_track(project, "a2", TrackKind.MEDIA)
    for track_id, asset_id, stream_id, clip_id in (
        ("a1", "first", "first-stream", "first-clip"),
        ("a2", "second", "second-stream", "second-clip"),
    ):
        insert_audio(
            project,
            track_id=track_id,
            asset_id=asset_id,
            stream_id=stream_id,
            clip_id=clip_id,
            at=Time.zero(),
            duration=Time.seconds(1),
        )
    mix = resolve_preview_audio_at(_program(project), Time(1, 2))
    assert isinstance(mix, ResolvedPreviewAudioMix)
    assert mix.timeline_range == TimeRange(Time(1, 2), Time(1, 2))
    assert tuple(value.track_id for value in mix.contributions) == ("a1", "a2")
    assert tuple(value.clip_id for value in mix.contributions) == (
        "first-clip",
        "second-clip",
    )
    assert all(
        value.timeline_range == mix.timeline_range
        for value in mix.contributions
    )
    with pytest.raises(ValueError):
        ResolvedPreviewAudioMix(
            timeline_id=mix.timeline_id,
            timeline_range=mix.timeline_range,
            contributions=mix.contributions[:1],
        )


def test_preview_audio_maps_program_time_through_clip_speed() -> None:
    """Preview audio must not resolve a speed Clip at its 1x source time."""

    project = make_project()
    add_asset(project, asset_id="audio", audio_id="stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="stream",
        clip_id="clip",
        at=Time.zero(),
        duration=Time.seconds(2),
        source_start=Time.seconds(4),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.set_clip_speed("clip", Fraction(2))

    result = resolve_preview_audio_at(_program(project), Time(1, 4))
    assert isinstance(result, ResolvedPreviewAudioContent)
    assert result.speed == 2
    assert result.source_range.start == Time.seconds(4) + Time(1, 2)
    assert result.source_range.duration == Time(3, 2)
