from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from movix.app import (
    PreviewAudioSilenceReason,
    ResolvedPreviewAudioContent,
    ResolvedPreviewAudioSilence,
    ResolvedPreviewOutsideTimeline,
    has_future_linked_preview_audio,
    resolve_preview_audio_at,
)
from movix.core import (
    CoreError,
    ErrorCode,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    LinkedAVSplitIds,
    Project,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)

from tests.core.support import (
    local_media_target,
    make_empty_project,
    make_linked_av_scenario,
)


def _program(project: Project, timeline_id: str) -> ProgramEvaluationSuccess:
    result = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "preview-audio-test",
            project.id,
            project.sequence.id,
            timeline_id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def test_bound_linked_content_trims_from_exact_transport_time_read_only() -> None:
    scenario = make_linked_av_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        video_presentation_offset=Time.seconds(1),
        audio_presentation_offset=Time(1, 2),
        asset_start=Time.seconds(2),
        duration=Time.seconds(4),
    )
    before = create_project_semantic_snapshot(scenario.project)

    result = resolve_preview_audio_at(
        _program(scenario.project, scenario.timeline.id),
        Time(1, 100),
    )

    assert isinstance(result, ResolvedPreviewAudioContent)
    assert result.timeline_range == TimeRange(Time(1, 100), Time(399, 100))
    assert result.link_id == "link-left"
    assert result.track_id == "track-a1"
    assert result.clip_id == "clip-audio-left"
    assert result.asset_id == "asset-1"
    assert result.stream_id == "audio-0"
    assert result.linked_video_stream_id == "video-0"
    assert result.media_target == LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX, "/project/media/camera-av.mp4"
    )
    assert result.source_range == TimeRange(Time(151, 100), Time(399, 100))
    assert result.asset_presentation_range == TimeRange(
        Time(201, 100),
        Time(399, 100),
    )
    assert result.declared_sample_rate == 48_000
    assert result.binding is not None
    assert result.binding.container_stream_index == 5
    assert result.linked_video_binding is not None
    assert result.linked_video_binding.container_stream_index == 2
    assert create_project_semantic_snapshot(scenario.project) == before

    with pytest.raises(FrozenInstanceError):
        result.media_target = local_media_target("changed.mp4")  # type: ignore[misc]


def test_bound_and_unbound_links_have_same_domain_resolution() -> None:
    bound_scenario = make_linked_av_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
    )
    unbound_scenario = make_linked_av_scenario(source_rate=None)

    bound = resolve_preview_audio_at(
        _program(bound_scenario.project, bound_scenario.timeline.id),
        Time.zero(),
    )
    unbound = resolve_preview_audio_at(
        _program(unbound_scenario.project, unbound_scenario.timeline.id),
        Time.zero(),
    )

    assert isinstance(bound, ResolvedPreviewAudioContent)
    assert isinstance(unbound, ResolvedPreviewAudioContent)
    assert replace(bound, binding=None, linked_video_binding=None) == unbound
    assert unbound.binding is None
    assert unbound.linked_video_binding is None


def test_mixed_binding_remains_content_without_inferring_audio_stream() -> None:
    scenario = make_linked_av_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=False,
    )

    result = resolve_preview_audio_at(
        _program(scenario.project, scenario.timeline.id),
        Time.zero(),
    )

    assert isinstance(result, ResolvedPreviewAudioContent)
    assert result.binding is None
    assert result.linked_video_binding is not None
    assert result.linked_video_binding.container_stream_index == 2


def test_top_unlinked_video_silences_and_splits_lower_linked_segment() -> None:
    scenario = make_linked_av_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
    )
    top_track = scenario.editor.add_track(
        track_id="track-v2",
        name="V2",
        kind=TrackKind.VIDEO,
    )
    scenario.editor.insert_media_clip(
        track_id=top_track.id,
        clip_id="clip-top-unlinked",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(8), Time.seconds(1)),
    )

    before_overlay = resolve_preview_audio_at(
        _program(scenario.project, scenario.timeline.id),
        Time.zero(),
    )
    overlay = resolve_preview_audio_at(
        _program(scenario.project, scenario.timeline.id),
        Time(3, 2),
    )
    after_overlay = resolve_preview_audio_at(
        _program(scenario.project, scenario.timeline.id),
        Time.seconds(2),
    )

    assert isinstance(before_overlay, ResolvedPreviewAudioContent)
    assert before_overlay.timeline_range == TimeRange(
        Time.zero(),
        Time.seconds(1),
    )
    assert isinstance(overlay, ResolvedPreviewAudioSilence)
    assert overlay.reason is PreviewAudioSilenceReason.VISIBLE_VIDEO_UNLINKED
    assert overlay.timeline_range == TimeRange(Time(3, 2), Time(1, 2))
    assert isinstance(after_overlay, ResolvedPreviewAudioContent)
    assert after_overlay.timeline_range == TimeRange(
        Time.seconds(2),
        Time.seconds(2),
    )
    assert after_overlay.source_range.start == Time.seconds(4)


def test_gap_video_only_and_outside_have_explicit_results() -> None:
    project = make_empty_project(
        name="Silence",
        project_id="project-silence",
        edit_rate=FrameRate(25),
    )
    asset = project.add_asset(
        asset_id="asset-video-only",
        name="Video only",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/video-only.mp4"
        ),
        streams=(VideoStream(id="video-0", duration=Time.seconds(5)),),
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="track-v1",
        name="V1",
        kind=TrackKind.VIDEO,
    )
    editor.insert_media_clip(
        track_id=video_track.id,
        clip_id="clip-video-only",
        asset_id=asset.id,
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    editor.insert_media_clip(
        track_id=video_track.id,
        clip_id="clip-video-tail",
        asset_id=asset.id,
        stream_id="video-0",
        at=Time.seconds(3),
        source_range=TimeRange(Time.seconds(2), Time.seconds(1)),
    )

    program = _program(project, timeline.id)
    first_gap = resolve_preview_audio_at(program, Time(1, 100))
    video_only = resolve_preview_audio_at(program, Time.seconds(1))
    second_gap = resolve_preview_audio_at(program, Time.seconds(2))
    outside = resolve_preview_audio_at(program, Time.seconds(4))

    assert isinstance(first_gap, ResolvedPreviewAudioSilence)
    assert first_gap.reason is PreviewAudioSilenceReason.VIDEO_GAP
    assert first_gap.timeline_range == TimeRange(Time(1, 100), Time(99, 100))
    assert isinstance(video_only, ResolvedPreviewAudioSilence)
    assert video_only.reason is PreviewAudioSilenceReason.VIDEO_ONLY_ASSET
    assert video_only.timeline_range == TimeRange(
        Time.seconds(1),
        Time.seconds(1),
    )
    assert isinstance(second_gap, ResolvedPreviewAudioSilence)
    assert second_gap.reason is PreviewAudioSilenceReason.VIDEO_GAP
    assert second_gap.timeline_range == TimeRange(
        Time.seconds(2),
        Time.seconds(1),
    )
    assert isinstance(outside, ResolvedPreviewOutsideTimeline)
    assert outside.timeline_time == outside.timeline_duration == Time.seconds(4)


def test_adjacent_linked_cut_selects_right_link_at_half_open_boundary() -> None:
    scenario = make_linked_av_scenario(source_rate=None)
    split = scenario.editor.split_linked_av(
        scenario.pair.link.id,
        Time.seconds(2),
        right_ids=LinkedAVSplitIds(
            right_video_clip_id="clip-video-right",
            right_audio_clip_id="clip-audio-right",
            right_link_id="link-right",
        ),
    )

    left = resolve_preview_audio_at(
        _program(scenario.project, scenario.timeline.id),
        Time(49, 25),
    )
    right = resolve_preview_audio_at(
        _program(scenario.project, scenario.timeline.id),
        Time.seconds(2),
    )

    assert isinstance(left, ResolvedPreviewAudioContent)
    assert left.link_id == split.left.link.id
    assert left.timeline_range.end == Time.seconds(2)
    assert isinstance(right, ResolvedPreviewAudioContent)
    assert right.link_id == split.right.link.id == "link-right"
    assert right.timeline_range.start == Time.seconds(2)
    assert right.source_range.start == split.right.audio.source_range.start


def test_future_linked_audio_scan_crosses_gap_without_inferring_from_link_count() -> None:
    scenario = make_linked_av_scenario(source_rate=None)
    scenario.editor.move_linked_av(
        scenario.pair.link.id,
        new_start=Time.seconds(1),
    )

    assert has_future_linked_preview_audio(
        _program(scenario.project, scenario.timeline.id),
        Time.zero(),
    )
    assert not has_future_linked_preview_audio(
        _program(scenario.project, scenario.timeline.id),
        scenario.project.get_timeline(scenario.timeline.id).duration,
    )


def test_invalid_time_is_core_error_and_project_remains_unchanged() -> None:
    scenario = make_linked_av_scenario(source_rate=None)
    before = create_project_semantic_snapshot(scenario.project)

    with pytest.raises(CoreError) as raised:
        resolve_preview_audio_at(
            _program(scenario.project, scenario.timeline.id),
            Time(-1, 25),
        )

    assert raised.value.code is ErrorCode.INVALID_TIME
    assert create_project_semantic_snapshot(scenario.project) == before
