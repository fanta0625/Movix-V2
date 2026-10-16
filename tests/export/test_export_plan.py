from __future__ import annotations

from dataclasses import FrozenInstanceError
from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.export import (
    EXPORT_AUDIO_SAMPLE_RATE,
    EXPORT_PLAN_VERSION,
    ExportChromaSubsampling,
    ExportColorMatrix,
    ExportColorPrimaries,
    ExportColorRange,
    ExportColorTransfer,
    ExportDynamicRange,
    ExportPlanError,
    ExportPlanErrorCode,
    ExportPresetId,
    ExportVideoFrameKind,
    ObservedSourceStream,
    SourceMediaRevision,
    SourceRevisionObserver,
    get_export_preset,
    resolve_export_video_frame,
    video_frame_index_at_or_after,
)
from tests.core.support import (
    insert_media_clip,
    make_empty_project,
)

from .support import (
    build_test_export_plan,
    make_export_program,
    make_export_scenario,
)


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
    before = create_project_semantic_snapshot(scenario.project)

    plan = build_test_export_plan(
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
    assert len(segment.audio_contributions) == 1
    audio = segment.audio_contributions[0]
    assert audio.source_sample_window is not None
    assert audio.source_sample_window.source_start_sample == 14_700
    assert audio.source_sample_window.output_end_frame == 96_000
    assert segment.source_time_for_output_frame(1) == Time(16001, 48000)
    assert create_project_semantic_snapshot(scenario.project) == before
    with pytest.raises(FrozenInstanceError):
        plan.video_frame_count = 1  # type: ignore[misc]


def test_build_plan_does_not_change_history_cursor_saved_cursor_or_dirty() -> None:
    scenario = make_export_scenario(source_rate=None, duration=Time.seconds(1))
    before = create_project_semantic_snapshot(scenario.project)

    build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert create_project_semantic_snapshot(scenario.project) == before


def test_hard_cut_is_half_open_and_not_merged_across_clip_identity() -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    editor = scenario.project.edit_timeline(scenario.timeline_id)
    split_left, split_right = editor.split_clip(
        "video-left",
        Time.seconds(1),
        new_clip_id="video-right",
        new_element_ids=("video-left-element-new", "audio-left-element-new"),
    )

    plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert [segment.timeline_range for segment in plan.segments] == [
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.seconds(1), Time.seconds(1)),
    ]
    assert len(plan.segments[0].video_layers) == 1
    assert plan.segments[0].video_layers[0].clip_id == split_left.id
    assert len(plan.segments[1].video_layers) == 1
    assert plan.segments[1].video_layers[0].clip_id == split_right.id
    assert resolve_export_video_frame(plan, 24).segment_index == 0
    assert resolve_export_video_frame(plan, 25).segment_index == 1


def test_overlapping_layer_boundaries_partition_the_ordered_stack() -> None:
    scenario = make_export_scenario(source_rate=None, duration=Time.seconds(2))
    editor = scenario.project.edit_timeline(scenario.timeline_id)
    lower = editor.add_track(
        track_id="v0",
        name="Lower",
        kind=TrackKind.MEDIA,
    )
    editor.reorder_track("v0", 0)
    insert_media_clip(
        editor,
        scenario.project,
        track_id=lower.id,
        asset_id="asset-0",
        stream_id="video-0",
        at=Time(12, 25),
        source_range=TimeRange(Time.seconds(5), Time.seconds(1)),
        clip_id="lower-video",
    )

    plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    # The lower layer's start/end are real ordered-layer boundaries, so the
    # segment partition includes them and each segment exposes its stack in
    # bottom-to-top order.
    assert [
        [layer.clip_id for layer in segment.video_layers]
        for segment in plan.segments
    ] == [
        ["video-left"],
        ["lower-video", "video-left"],
        ["video-left"],
    ]


def test_video_overlay_does_not_change_independent_audio_policy() -> None:
    scenario = make_export_scenario(source_rate=None, duration=Time.seconds(3))
    editor = scenario.project.edit_timeline(scenario.timeline_id)
    top = editor.add_track(track_id="v2", name="V2", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        scenario.project,
        track_id=top.id,
        asset_id="asset-0",
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(5), Time.seconds(1)),
        clip_id="top-unlinked",
    )

    plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert len(plan.segments) == 3
    # The unlinked top video overlay changes no audio contribution: every
    # audio-bearing segment still belongs to the linked clip only.
    audio_clip_ids = {
        contribution.clip_id
        for segment in plan.segments
        for contribution in segment.audio_contributions
    }
    assert audio_clip_ids == {"video-left"}


def test_gap_emits_black_and_silence_while_later_audio_creates_stream() -> None:
    scenario = make_export_scenario(source_rate=None, duration=Time.seconds(1))
    editor = scenario.project.edit_timeline(scenario.timeline_id)
    editor.move_clip("video-left", target_track_id="v1", at=Time.seconds(1))

    plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert plan.has_audio_stream
    assert len(plan.segments) == 2
    assert plan.segments[0].video_layers == ()
    assert plan.segments[0].audio_contributions == ()
    assert resolve_export_video_frame(plan, 0).kind is ExportVideoFrameKind.BLACK
    assert len(plan.segments[1].audio_contributions) == 1
    assert plan.segments[0].audio_output_window.end_frame == 48_000
    assert plan.segments[1].audio_output_window.start_frame == 48_000


def test_video_only_plan_has_no_audio_stream_but_keeps_canonical_audio_grid() -> None:
    scenario = make_export_scenario(linked=False, duration=Time.seconds(1))

    plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.PORTRAIT_1080P_V0_1,
    )

    assert not plan.has_audio_stream
    assert plan.audio_frame_count == 48_000
    assert plan.segments[0].audio_contributions == ()


def test_fractional_edit_rate_tail_padding_uses_ceil_absolute_grids() -> None:
    rate = FrameRate(30_000, 1_001)
    scenario = make_export_scenario(
        edit_rate=rate,
        source_rate=rate,
        duration=Time.frames(29, rate),
    )

    plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    duration = Time.frames(29, rate)
    assert video_frame_index_at_or_after(duration, rate) == 29
    assert plan.video_frame_count == 29
    assert plan.encoded_duration == duration
    assert plan.timeline_audio_frame_count == 46_447
    assert plan.audio_frame_count == 46_447
    assert plan.audio_padding_window is None
    last = resolve_export_video_frame(plan, 28)
    assert last.timeline_time == Time.frames(28, rate)
    assert last.kind is ExportVideoFrameKind.CONTENT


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
    plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.PORTRAIT_1080P_V0_1,
    )

    target = resolve_export_video_frame(plan, 1)
    layer = target.layer_targets[0]
    assert layer.source_time == layer.sample_time == Time(37, 50)
    assert layer.source_frame is None
    assert plan.segments[0].video_layers
    assert (
        plan.segments[0].video_layers[0].frame_rate_mode
        is VideoFrameRateMode.VARIABLE
    )
    assert plan.segments[0].video_layers[0].display_transform == transform


def test_nearest_frame_target_matches_core_conform_resolution() -> None:
    scenario = make_export_scenario(
        edit_rate=FrameRate(25),
        source_rate=FrameRate(24),
        source_start=Time(1, 100),
        duration=Time.seconds(1),
    )
    plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    target = resolve_export_video_frame(plan, 1)
    program = make_export_program(scenario.project, scenario.timeline_id)
    at = Time.frames(1, FrameRate(25))
    program_segment = next(
        segment
        for segment in program.semantics.segments
        if segment.timeline_range.start <= at < segment.timeline_range.end
    )
    layer = program_segment.video_layers[0]
    expected = layer.source_range.start + (at - program_segment.timeline_range.start)
    assert target.layer_targets[0].source_time == expected


def test_unknown_audio_sample_rate_preserves_phase_without_inventing_ownership() -> None:
    scenario = make_export_scenario(source_rate=None, sample_rate=None)
    plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    segment = plan.segments[0]
    assert len(segment.audio_contributions) == 1
    audio = segment.audio_contributions[0]
    assert audio.declared_sample_rate is None
    assert audio.source_sample_window is None
    assert segment.source_time_for_output_frame(1) == Time(1, 48_000)


def test_unbound_is_preserved_for_strict_backend_preflight_without_fallback() -> None:
    scenario = make_export_scenario(source_rate=None, bound=False)
    plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert plan.segments[0].video_layers
    assert plan.segments[0].video_layers[0].binding is None
    assert len(plan.segments[0].audio_contributions) == 1
    assert plan.segments[0].audio_contributions[0].binding is None
    request = plan.source_revision_requests[0]
    assert {requirement.core_stream_id for requirement in request.streams} == {
        "video-0",
        "audio-0",
    }
    assert all(requirement.binding is None for requirement in request.streams)


def test_audio_only_program_builds_black_video_and_frame_range_stays_structural() -> None:
    project = make_empty_project(
        name="Audio only",
        project_id="audio-only",
        edit_rate=FrameRate(25),
    )
    asset = project.add_asset(
        asset_id="asset-audio",
        name="Audio",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/audio.wav"
        ),
        streams=(AudioStream(id="audio-0", sample_rate=48_000),),
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    track = editor.add_track(track_id="a1", name="A1", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        project,
        track_id=track.id,
        clip_id="audio-clip",
        asset_id=asset.id,
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )

    from movix.program import ProgramInputCorrelation, evaluate_full_program

    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "session-audio-only",
            project.id,
            project.sequence.id,
            timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    plan = build_test_export_plan(
        project,
        timeline.id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    assert plan.has_audio_stream
    assert plan.segments[0].video_layers == ()
    assert len(plan.segments[0].audio_contributions) == 1
    assert resolve_export_video_frame(plan, 0).kind is ExportVideoFrameKind.BLACK

    scenario = make_export_scenario()
    video_plan = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    with pytest.raises(ExportPlanError) as out_of_range:
        resolve_export_video_frame(video_plan, video_plan.video_frame_count)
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
        media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS, "C:/projects/movix/media/source.mp4"
        ),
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
        ) -> SourceMediaRevision:
            return revision

    observer: SourceRevisionObserver = FakeObserver()
    assert observer.observe(object()) == revision  # type: ignore[arg-type]
    assert not hasattr(revision, "content_hash")
    with pytest.raises(FrozenInstanceError):
        revision.size_bytes = 124  # type: ignore[misc]
