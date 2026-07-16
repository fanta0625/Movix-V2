from __future__ import annotations

from dataclasses import FrozenInstanceError
from fractions import Fraction

import pytest

from movix.app import (
    ResolvedPreviewAudioContent,
    ResolvedPreviewAudioSilence,
    resolve_preview_audio_at,
)
from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    FrameRate,
    LinkedAVSplitIds,
    Project,
    ResolvedVideoContent,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
    resolve_video_at,
)
from movix.export import (
    EXPORT_AUDIO_SAMPLE_RATE,
    EXPORT_PLAN_VERSION,
    ExportAudioSilenceReason,
    ExportChromaSubsampling,
    ExportColorMatrix,
    ExportColorPrimaries,
    ExportColorRange,
    ExportColorTransfer,
    ExportDynamicRange,
    ExportFitMode,
    ExportPlanError,
    ExportPlanErrorCode,
    ExportPresetId,
    ExportVideoFrameKind,
    ObservedSourceStream,
    SourceMediaRevision,
    SourceRevisionContext,
    SourceRevisionObserver,
    build_export_plan,
    get_export_preset,
    resolve_export_video_frame,
    video_frame_index_at_or_after,
)
from movix.editing import TimelineEditSession

from .support import make_export_scenario


@pytest.mark.parametrize(
    ("preset_id", "size"),
    [
        (ExportPresetId.LANDSCAPE_1080P_V0_1, (1_920, 1_080)),
        (ExportPresetId.PORTRAIT_1080P_V0_1, (1_080, 1_920)),
    ],
)
def test_explicit_versioned_presets_share_fixed_product_envelope(
    preset_id: ExportPresetId,
    size: tuple[int, int],
) -> None:
    preset = get_export_preset(preset_id, FrameRate(30_000, 1_001))

    assert (preset.video.width, preset.video.height) == size
    assert preset.video.frame_rate == FrameRate(30_000, 1_001)
    assert preset.video.pixel_format == "yuv420p"
    assert preset.video.fit_mode is ExportFitMode.FIT
    color = preset.video.output_color_contract
    assert color.dynamic_range is ExportDynamicRange.SDR
    assert color.primaries is ExportColorPrimaries.BT709
    assert color.transfer is ExportColorTransfer.BT709
    assert color.matrix is ExportColorMatrix.BT709
    assert color.range is ExportColorRange.LIMITED
    assert (
        color.sample_aspect_ratio_numerator,
        color.sample_aspect_ratio_denominator,
    ) == (1, 1)
    assert color.bit_depth == 8
    assert color.chroma_subsampling is ExportChromaSubsampling.YUV420
    assert preset.audio.sample_rate == 48_000
    assert preset.audio.channel_count == 2
    assert (preset.container, preset.video_codec, preset.audio_codec) == (
        "mp4",
        "h264",
        "aac_lc",
    )


def test_preset_is_required_and_frame_rate_uses_v0_11_allowlist() -> None:
    with pytest.raises(ExportPlanError) as missing:
        get_export_preset("landscape", FrameRate(25))  # type: ignore[arg-type]
    with pytest.raises(ExportPlanError) as unsupported:
        get_export_preset(
            ExportPresetId.LANDSCAPE_1080P_V0_1,
            FrameRate(15),
        )

    assert missing.value.code is ExportPlanErrorCode.PRESET_UNSUPPORTED
    assert unsupported.value.code is ExportPlanErrorCode.FRAME_RATE_UNSUPPORTED


def test_linked_plan_is_immutable_exact_and_project_read_only() -> None:
    scenario = make_export_scenario(
        source_rate=None,
        sample_rate=44_100,
        source_start=Time(1, 3),
        duration=Time.seconds(2),
    )
    before = scenario.project.to_dict()

    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert plan.plan_version == EXPORT_PLAN_VERSION
    assert plan.timeline_duration == plan.encoded_duration == Time.seconds(2)
    assert plan.video_frame_count == 50
    assert plan.timeline_audio_frame_count == plan.audio_frame_count == 96_000
    assert plan.audio_padding_window is None
    assert plan.has_audio_stream
    assert len(plan.segments) == 1
    segment = plan.segments[0]
    assert segment.audio is not None
    assert segment.audio.source_sample_window is not None
    assert segment.audio.source_sample_window.source_start_sample == 14_700
    assert segment.audio.source_sample_window.output_end_frame == 96_000
    assert segment.source_time_for_output_frame(1) == Time(16001, 48000)
    assert scenario.project.to_dict() == before
    with pytest.raises(FrozenInstanceError):
        plan.video_frame_count = 1  # type: ignore[misc]


def test_build_plan_does_not_change_history_cursor_saved_cursor_or_dirty() -> None:
    scenario = make_export_scenario(source_rate=None, duration=Time.seconds(1))
    session = TimelineEditSession(
        project=scenario.project,
        timeline_id=scenario.timeline_id,
    )
    result = session.move("video-left", new_start=Time.seconds(1))
    assert result.accepted
    before = (
        session.history.entries,
        session.history.cursor,
        session.history.saved_cursor,
        session.is_dirty,
    )

    build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert (
        session.history.entries,
        session.history.cursor,
        session.history.saved_cursor,
        session.is_dirty,
    ) == before


def test_hard_cut_is_half_open_and_not_merged_across_clip_identity() -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    editor = scenario.project.edit_timeline(scenario.timeline_id)
    split = editor.split_linked_av(
        "link-left",
        Time.seconds(1),
        right_ids=LinkedAVSplitIds(
            right_video_clip_id="video-right",
            right_audio_clip_id="audio-right",
            right_link_id="link-right",
        ),
    )

    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert [segment.timeline_range for segment in plan.segments] == [
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.seconds(1), Time.seconds(1)),
    ]
    assert plan.segments[0].video is not None
    assert plan.segments[0].video.clip_id == split.left.video.id
    assert plan.segments[1].video is not None
    assert plan.segments[1].video.clip_id == split.right.video.id
    assert resolve_export_video_frame(plan, 24).segment_index == 0
    assert resolve_export_video_frame(plan, 25).segment_index == 1


def test_irrelevant_lower_layer_boundaries_merge_to_maximal_visible_segment() -> None:
    scenario = make_export_scenario(source_rate=None, duration=Time.seconds(2))
    editor = scenario.project.edit_timeline(scenario.timeline_id)
    lower = editor.add_track(
        track_id="v0",
        name="Lower",
        kind=TrackKind.VIDEO,
        index=0,
    )
    editor.insert_media_clip(
        track_id=lower.id,
        asset_id="asset-0",
        stream_id="video-0",
        at=Time(12, 25),
        source_range=TimeRange(Time.seconds(5), Time.seconds(1)),
        clip_id="lower-video",
    )

    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert len(plan.segments) == 1
    assert plan.segments[0].video is not None
    assert plan.segments[0].video.clip_id == "video-left"


def test_top_visible_unlinked_overlay_matches_preview_program_policy() -> None:
    scenario = make_export_scenario(source_rate=None, duration=Time.seconds(3))
    editor = scenario.project.edit_timeline(scenario.timeline_id)
    top = editor.add_track(track_id="v2", name="V2", kind=TrackKind.VIDEO)
    editor.insert_media_clip(
        track_id=top.id,
        asset_id="asset-0",
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(5), Time.seconds(1)),
        clip_id="top-unlinked",
    )

    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert len(plan.segments) == 3
    for segment in plan.segments:
        preview = resolve_preview_audio_at(
            scenario.project,
            scenario.timeline_id,
            segment.timeline_range.start,
        )
        if segment.audio is not None:
            assert isinstance(preview, ResolvedPreviewAudioContent)
            assert preview.link_id == segment.audio.link_id
        else:
            assert isinstance(preview, ResolvedPreviewAudioSilence)
            assert preview.reason.value == segment.audio_silence_reason.value
    assert plan.segments[1].audio_silence_reason is (
        ExportAudioSilenceReason.VISIBLE_VIDEO_UNLINKED
    )


def test_gap_emits_black_and_silence_while_later_linked_audio_creates_stream() -> None:
    scenario = make_export_scenario(source_rate=None, duration=Time.seconds(1))
    editor = scenario.project.edit_timeline(scenario.timeline_id)
    editor.move_linked_av("link-left", new_start=Time.seconds(1))
    subtitle = editor.add_track(
        track_id="s1",
        name="Duration",
        kind=TrackKind.SUBTITLE,
    )
    editor.insert_text_clip(
        track_id=subtitle.id,
        clip_id="duration",
        text="duration",
        timeline_range=TimeRange(Time.zero(), Time.seconds(2)),
    )

    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert plan.has_audio_stream
    assert len(plan.segments) == 2
    assert plan.segments[0].video is None
    assert plan.segments[0].audio_silence_reason is ExportAudioSilenceReason.VIDEO_GAP
    assert resolve_export_video_frame(plan, 0).kind is ExportVideoFrameKind.BLACK
    assert plan.segments[1].audio is not None
    assert plan.segments[0].audio_output_window.end_frame == 48_000
    assert plan.segments[1].audio_output_window.start_frame == 48_000


def test_video_only_plan_has_no_audio_stream_but_keeps_canonical_audio_grid() -> None:
    scenario = make_export_scenario(linked=False, duration=Time.seconds(1))

    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.PORTRAIT_1080P_V0_1,
    )

    assert not plan.has_audio_stream
    assert plan.audio_frame_count == 48_000
    assert plan.segments[0].audio is None
    assert plan.segments[0].audio_silence_reason is (
        ExportAudioSilenceReason.VIDEO_ONLY_ASSET
    )


def test_fractional_edit_rate_tail_padding_uses_ceil_absolute_grids() -> None:
    rate = FrameRate(30_000, 1_001)
    scenario = make_export_scenario(
        edit_rate=rate,
        source_rate=rate,
        duration=Time.frames(1, rate),
    )
    editor = scenario.project.edit_timeline(scenario.timeline_id)
    subtitle = editor.add_track(
        track_id="s1",
        name="Duration",
        kind=TrackKind.SUBTITLE,
    )
    editor.insert_text_clip(
        track_id=subtitle.id,
        clip_id="duration",
        text="duration",
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
    )

    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert video_frame_index_at_or_after(Time.seconds(1), rate) == 30
    assert plan.video_frame_count == 30
    assert plan.encoded_duration == Time(1_001, 1_000)
    assert plan.timeline_audio_frame_count == 48_000
    assert plan.audio_frame_count == 48_048
    assert plan.audio_padding_window is not None
    assert (
        plan.audio_padding_window.start_frame,
        plan.audio_padding_window.end_frame,
    ) == (48_000, 48_048)
    last = resolve_export_video_frame(plan, 29)
    assert last.timeline_time == Time.frames(29, rate)
    assert last.kind is ExportVideoFrameKind.BLACK


def test_vfr_target_preserves_exact_source_time_and_display_transform() -> None:
    transform = VideoDisplayTransform(
        rotation_degrees_cw=90,
        mirrored_horizontally=True,
    )
    scenario = make_export_scenario(
        source_rate=None,
        source_rate_mode=VideoFrameRateMode.VARIABLE,
        source_start=Time(7, 10),
        display_transform=transform,
    )
    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.PORTRAIT_1080P_V0_1,
    )

    target = resolve_export_video_frame(plan, 1)
    assert target.source_time == target.sample_time == Time(37, 50)
    assert target.source_frame is None
    assert plan.segments[0].video is not None
    assert plan.segments[0].video.frame_rate_mode is VideoFrameRateMode.VARIABLE
    assert plan.segments[0].video.display_transform == transform


def test_nearest_frame_target_matches_core_conform_resolution() -> None:
    scenario = make_export_scenario(
        edit_rate=FrameRate(25),
        source_rate=FrameRate(24),
        source_start=Time(1, 100),
        duration=Time.seconds(1),
    )
    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    target = resolve_export_video_frame(plan, 1)
    core = resolve_video_at(
        scenario.project,
        scenario.timeline_id,
        Time.frames(1, FrameRate(25)),
    )

    assert isinstance(core, ResolvedVideoContent)
    assert target.source_time == core.visible.source_time
    assert target.sample_time == core.visible.sample_time
    assert target.source_frame == core.visible.source_frame


def test_unknown_audio_sample_rate_preserves_phase_without_inventing_ownership() -> None:
    scenario = make_export_scenario(source_rate=None, sample_rate=None)
    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    segment = plan.segments[0]
    assert segment.audio is not None
    assert segment.audio.declared_sample_rate is None
    assert segment.audio.source_sample_window is None
    assert segment.source_time_for_output_frame(1) == Time(1, 48_000)


def test_unbound_is_preserved_for_strict_backend_preflight_without_fallback() -> None:
    scenario = make_export_scenario(source_rate=None, bound=False)
    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert plan.segments[0].video is not None
    assert plan.segments[0].video.binding is None
    assert plan.segments[0].audio is not None
    assert plan.segments[0].audio.binding is None
    request = plan.source_revision_requests[0]
    assert {requirement.core_stream_id for requirement in request.streams} == {
        "video-0",
        "audio-0",
    }
    assert all(requirement.binding is None for requirement in request.streams)


def test_no_video_program_and_frame_range_fail_structurally() -> None:
    project = Project.create(name="Audio only", project_id="audio-only")
    asset = project.add_asset(
        asset_id="asset-audio",
        name="Audio",
        uri="audio.wav",
        streams=(AudioStream(id="audio-0", sample_rate=48_000),),
    )
    timeline = project.create_timeline(
        timeline_id="timeline-main",
        name="Main",
        edit_rate=FrameRate(25),
    )
    editor = project.edit_timeline(timeline.id)
    track = editor.add_track(track_id="a1", name="A1", kind=TrackKind.AUDIO)
    editor.insert_media_clip(
        track_id=track.id,
        asset_id=asset.id,
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )

    with pytest.raises(ExportPlanError) as no_video:
        build_export_plan(
            project,
            timeline.id,
            ExportPresetId.LANDSCAPE_1080P_V0_1,
        )
    assert no_video.value.code is ExportPlanErrorCode.NO_VIDEO_PROGRAM

    scenario = make_export_scenario()
    plan = build_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    with pytest.raises(ExportPlanError) as out_of_range:
        resolve_export_video_frame(plan, plan.video_frame_count)
    assert out_of_range.value.code is ExportPlanErrorCode.FRAME_INDEX_OUT_OF_RANGE


def test_source_revision_values_and_port_are_pure_and_do_not_claim_byte_snapshot() -> None:
    stream = ObservedSourceStream(
        asset_id="asset-0",
        core_stream_id="video-0",
        binding=ContainerStreamBinding(4, StreamKind.VIDEO, 40),
        time_base=Fraction(1, 90_000),
        first_presentation_time=Time(9_000, 90_000),
        duration=Time.seconds(2),
        width=1_920,
        height=1_080,
        frame_rate_mode=VideoFrameRateMode.CONSTANT,
        frame_rate=FrameRate(25),
    )
    revision = SourceMediaRevision(
        job_id="job-1",
        uri="media/source.mp4",
        canonical_path="C:/media/source.mp4",
        file_identity="volume:file",
        size_bytes=123,
        modified_time_ns=456,
        observed_at_ns=789,
        streams=(stream,),
    )

    class FakeObserver:
        def observe(
            self,
            request: object,
            *,
            context: SourceRevisionContext,
        ) -> SourceMediaRevision:
            assert context.project_directory == "C:/projects/movix"
            return revision

    observer: SourceRevisionObserver = FakeObserver()
    assert observer.observe(  # type: ignore[arg-type]
        object(),
        context=SourceRevisionContext("C:/projects/movix"),
    ) == revision
    assert not hasattr(revision, "content_hash")
    with pytest.raises(FrozenInstanceError):
        revision.size_bytes = 124  # type: ignore[misc]
