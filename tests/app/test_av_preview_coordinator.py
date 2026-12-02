from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

import pytest

from movix.app import (
    AVPreviewCoordinator,
    AVPreviewFrame,
    AudioDeviceRunState,
    DecodeFallbackReason,
    DecodeSourceDecision,
    DecodeSourceKind,
    FakeAudioDecoder,
    FakeAudioDevice,
    FakePlaybackClock,
    FakeVideoDecoder,
    PlaybackClockKind,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
    PlaybackWorkerFinished,
    PlaybackWorkerKind,
    PreviewDecodeSource,
    VisualStatus,
)
from movix.core import (
    ConformPolicy,
    FrameRate,
    Project,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)

from movix.ui import PreviewRequest

from tests.core.support import (
    make_composite_av_clip_scenario,
    make_composite_scenario,

    insert_av_clip,
    move_av_clip,)


@dataclass(frozen=True, slots=True)
class _Harness:
    coordinator: AVPreviewCoordinator
    project: Project
    clock: FakePlaybackClock
    device: FakeAudioDevice
    audio_decoder: FakeAudioDecoder
    video_decoder: FakeVideoDecoder


def test_open_preroll_pause_and_resume_use_exact_duration_observation() -> None:
    harness = _linked_harness()
    coordinator = harness.coordinator

    initial = coordinator.state
    buffering = coordinator.play()
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    playing = coordinator.accept_pcm_buffered(
        harness.audio_decoder.complete_next(marker_byte=3)
    )
    observed = coordinator.accept_audio_device_observation(
        harness.device.advance_frames(1_601)
    )
    paused = coordinator.pause()
    resumed = coordinator.play()

    assert initial.playback_status is PlaybackStatus.PAUSED
    assert initial.clock_kind is PlaybackClockKind.AUDIO_DEVICE
    assert buffering.playback_status is PlaybackStatus.BUFFERING
    assert playing.playback_status is PlaybackStatus.PLAYING
    assert observed.position == Time(1_601, 48_000)
    assert paused.position == Time(1_601, 48_000)
    assert paused.video_time == Time.zero()
    assert paused.playback_status is PlaybackStatus.PAUSED
    assert resumed.playback_status is PlaybackStatus.PLAYING
    assert resumed.device_epoch == playing.device_epoch
    assert ("suspend", playing.device_epoch) in harness.device.effects
    assert ("resume", playing.device_epoch) in harness.device.effects


@pytest.mark.parametrize("resume_before_delivery", [False, True])
def test_pause_preserves_worker_pcm_already_in_device_queue(
    resume_before_delivery: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = _linked_harness()
    monkeypatch.setattr(FakeAudioDevice, "accepts_worker_pcm", True)
    coordinator = harness.coordinator
    coordinator.play()
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    result = harness.audio_decoder.complete_next()
    for block in result.blocks:
        harness.device.write(block)

    paused = coordinator.pause()
    assert paused.playback_status is PlaybackStatus.PAUSED
    assert paused.audio_request is not None
    assert paused.audio_request.request_id == result.request_id
    if resume_before_delivery:
        coordinator.play()
    assert len(harness.audio_decoder.requests) == 1

    accepted = coordinator.accept_pcm_buffered(result)
    assert accepted.error is None
    assert accepted.submitted_until == result.timeline_range.end
    if not resume_before_delivery:
        assert accepted.playback_status is PlaybackStatus.PAUSED
        assert len(harness.audio_decoder.requests) == 1
        coordinator.play()
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING
    assert coordinator.state.device_epoch == result.device_epoch


def test_silent_only_run_uses_monotonic_clock_without_audio_device() -> None:
    scenario = make_composite_scenario(source_rate=None)
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video-unlinked",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    coordinator = harness.coordinator

    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    playing = coordinator.play()
    harness.clock.advance(Time(1, 10))
    advanced = coordinator.pump()

    assert playing.clock_kind is PlaybackClockKind.MONOTONIC
    assert playing.playback_status is PlaybackStatus.PLAYING
    assert advanced.position == Time(1, 10)
    assert harness.device.effects == ()
    assert harness.audio_decoder.requests == ()


def test_pause_while_waiting_for_silent_visual_does_not_advance_clock() -> None:
    scenario = make_composite_scenario(source_rate=None)
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video-unlinked",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    harness = _harness(scenario.project, scenario.timeline.id)

    buffering = harness.coordinator.play()
    harness.clock.advance(Time(1, 2))
    paused = harness.coordinator.pause()

    assert buffering.playback_status is PlaybackStatus.BUFFERING
    assert paused.playback_status is PlaybackStatus.PAUSED
    assert paused.position == Time.zero()
    assert not paused.requested_playing


def test_seek_into_tail_after_last_link_reselects_monotonic_for_remaining_run() -> None:
    scenario = make_composite_av_clip_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        duration=Time.seconds(1),
    )
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="video-only-tail",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(3), Time.seconds(1)),
    )
    harness = _harness(scenario.project, scenario.timeline.id)

    tail = harness.coordinator.seek(Time(3, 2))

    assert tail.position == Time(38, 25)
    assert tail.clock_kind is PlaybackClockKind.MONOTONIC
    assert tail.visual_status is VisualStatus.LOADING
    assert tail.video_request is not None


@pytest.mark.parametrize("worker_pcm", [False, True])
def test_gap_with_future_linked_audio_keeps_audio_master_and_submits_silence(
    worker_pcm: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = make_composite_av_clip_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
    )
    scenario.editor.move_av_clip(
        scenario.pair.id,
        new_start=Time.seconds(1),
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    monkeypatch.setattr(FakeAudioDevice, "accepts_worker_pcm", worker_pcm)

    state = harness.coordinator.play()

    assert state.clock_kind is PlaybackClockKind.AUDIO_DEVICE
    assert state.visual_status is VisualStatus.GAP
    assert state.playback_status is PlaybackStatus.PLAYING
    assert harness.audio_decoder.requests == ()
    assert harness.device.queued_blocks
    assert all(set(block.payload) <= {0} for block in harness.device.queued_blocks)


def test_single_audio_contribution_requests_the_existing_decoder_once() -> None:
    harness = _linked_harness(duration=Time(1, 5))

    state = harness.coordinator.play()

    assert state.playback_status is PlaybackStatus.BUFFERING
    assert state.error is None
    assert len(harness.audio_decoder.requests) == 1
    assert harness.device.accepted_blocks == ()


def test_multiple_preview_audio_contributions_are_aggregated_into_one_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.app.av_preview as implementation

    harness = _linked_harness()
    original = implementation._preview_audio_contributions

    def multiple(resolution):
        contributions = original(resolution)
        return contributions + contributions if contributions else contributions

    monkeypatch.setattr(
        implementation,
        "_preview_audio_contributions",
        multiple,
    )

    state = harness.coordinator.play()

    assert state.playback_status is PlaybackStatus.BUFFERING
    requests = harness.audio_decoder.requests
    assert len(requests) == 1
    assert len(requests[0].contributions) == 2
    assert requests[0].contributions[0].clip_id == requests[0].contributions[1].clip_id
    assert harness.device.accepted_blocks == ()


def test_audio_master_crosses_gap_to_linked_content_in_one_epoch() -> None:
    scenario = make_composite_av_clip_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        duration=Time.seconds(1),
    )
    scenario.editor.move_av_clip(
        scenario.pair.id,
        new_start=Time.seconds(1),
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    harness.coordinator.seek(Time(24, 25))
    old_epoch = harness.coordinator.state.device_epoch

    buffering = harness.coordinator.play()
    playing = harness.coordinator.accept_pcm_buffered(
        harness.audio_decoder.complete_next(marker_byte=9)
    )
    crossed = harness.coordinator.accept_audio_device_observation(
        harness.device.advance_frames(2_400)
    )

    assert buffering.visual_status is VisualStatus.GAP
    assert playing.playback_status is PlaybackStatus.PLAYING
    assert crossed.device_epoch == old_epoch + 1
    assert crossed.position == Time(101, 100)
    assert crossed.segment is not None
    assert crossed.segment.clip_id == scenario.pair.id
    assert any(set(block.payload) <= {0} for block in harness.device.accepted_blocks)
    assert any(set(block.payload) == {9} for block in harness.device.accepted_blocks)


def test_adjacent_linked_hard_cut_keeps_absolute_pcm_continuity() -> None:
    scenario = make_composite_av_clip_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        duration=Time.seconds(1),
    )
    next_pair = scenario.editor.insert_av_clip(
        video_track_id=scenario.video_track.id,
        audio_track_id=scenario.audio_track.id,
        asset_id=scenario.asset.id,
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(1),
        asset_source_range=TimeRange(Time.seconds(3), Time.seconds(1)),
        video_clip_id="clip-video-next",
        audio_clip_id="clip-audio-next",
        link_id="link-next",
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    harness.coordinator.seek(Time(24, 25))
    harness.coordinator.play()
    harness.coordinator.accept_video_frame(harness.video_decoder.complete_next())
    harness.coordinator.accept_pcm_buffered(
        harness.audio_decoder.complete_next(marker_byte=3)
    )
    playing = harness.coordinator.accept_pcm_buffered(
        harness.audio_decoder.complete_next(marker_byte=7)
    )
    crossed = harness.coordinator.accept_audio_device_observation(
        harness.device.advance_frames(2_400)
    )

    blocks = harness.device.accepted_blocks
    assert playing.playback_status is PlaybackStatus.PLAYING
    assert all(
        left.output_end_frame == right.output_start_frame
        for left, right in zip(blocks, blocks[1:])
    )
    assert crossed.position == Time(101, 100)
    assert crossed.segment is not None
    assert crossed.segment.clip_id == next_pair.id
    assert crossed.video_request is not None
    assert crossed.video_request.clip_id == next_pair.id


def test_independent_a1_a2_mix_crosses_video_hard_cut_without_clock_reselect() -> None:
    scenario = make_composite_av_clip_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        duration=Time.seconds(1),
    )
    # Rebuild the bound scenario as two independent audio clips that both span
    # a video hard cut, so A1 + A2 stay mixed across the cut.
    scenario.editor.remove_clip("clip-video-left")
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-v1",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(2), Time.seconds(1)),
    )
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-v2",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(3), Time.seconds(1)),
    )
    scenario.editor.insert_media_clip(
        track_id=scenario.audio_track.id,
        clip_id="clip-a1",
        asset_id=scenario.asset.id,
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
    )
    audio_track_2 = scenario.editor.add_track(
        track_id="track-a2", name="A2", kind=TrackKind.MEDIA
    )
    scenario.editor.insert_media_clip(
        track_id=audio_track_2.id,
        clip_id="clip-a2",
        asset_id=scenario.asset.id,
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(4), Time.seconds(2)),
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    harness.coordinator.seek(Time(24, 25))
    harness.coordinator.play()
    harness.coordinator.accept_video_frame(harness.video_decoder.complete_next())
    harness.coordinator.accept_pcm_buffered(
        harness.audio_decoder.complete_next(marker_byte=3)
    )
    harness.coordinator.accept_pcm_buffered(
        harness.audio_decoder.complete_next(marker_byte=7)
    )
    playing_epoch = harness.coordinator.state.device_epoch
    crossed = harness.coordinator.accept_audio_device_observation(
        harness.device.advance_frames(2_400)
    )

    # Independent A1 + A2 are one ordered contribution tuple in a single audio
    # request; the V1 -> V2 hard cut must not reselect the clock, mute, restart
    # the device epoch, or issue a second audio request.
    requests = harness.audio_decoder.requests
    assert requests
    assert all(len(request.contributions) == 2 for request in requests)
    assert all(
        {str(item.clip_id) for item in request.contributions}
        == {"clip-a1", "clip-a2"}
        for request in requests
    )
    assert crossed.device_epoch == playing_epoch
    assert crossed.playback_status is PlaybackStatus.PLAYING
    assert crossed.video_request is not None
    assert crossed.video_request.clip_id == "clip-v2"
    blocks = harness.device.accepted_blocks
    assert all(
        left.output_end_frame == right.output_start_frame
        for left, right in zip(blocks, blocks[1:])
    )


def test_unbound_link_is_media_error_and_never_silent_fallback() -> None:
    scenario = make_composite_av_clip_scenario(source_rate=None)
    harness = _harness(scenario.project, scenario.timeline.id)
    harness.coordinator.accept_video_frame(harness.video_decoder.complete_next())

    state = harness.coordinator.play()

    assert state.clock_kind is PlaybackClockKind.AUDIO_DEVICE
    assert state.playback_status is PlaybackStatus.ERROR
    assert state.error is not None
    assert state.error.kind is PlaybackErrorKind.MEDIA
    assert state.error.code == "media_binding_missing"


def test_zero_output_frame_segment_skips_to_eos_without_decoder_or_loop() -> None:
    scenario = make_composite_av_clip_scenario(
        edit_rate=FrameRate(96_000),
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        duration=Time(1, 96_000),
    )
    scenario.editor.move_av_clip(
        scenario.pair.id,
        new_start=Time(1, 96_000),
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    sought = harness.coordinator.seek(Time(1, 96_000))
    assert sought.video_request is not None
    harness.coordinator.accept_video_frame(harness.video_decoder.complete_next())

    ended = harness.coordinator.play()

    assert ended.playback_status is PlaybackStatus.ENDED
    assert ended.position == scenario.project.timeline.duration
    assert ended.error is None
    assert harness.audio_decoder.requests == ()


def test_zero_output_frame_segment_advances_to_next_content_request() -> None:
    scenario = make_composite_av_clip_scenario(
        edit_rate=FrameRate(96_000),
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        duration=Time(1, 96_000),
    )
    scenario.editor.move_av_clip(
        scenario.pair.id,
        new_start=Time(1, 96_000),
    )
    scenario.editor.insert_av_clip(
        video_track_id=scenario.video_track.id,
        audio_track_id=scenario.audio_track.id,
        asset_id=scenario.asset.id,
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time(2, 96_000),
        asset_source_range=TimeRange(Time.seconds(3), Time(4, 96_000)),
        video_clip_id="clip-video-next",
        audio_clip_id="clip-audio-next",
        link_id="link-next",
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    harness.coordinator.seek(Time(1, 96_000))
    harness.coordinator.accept_video_frame(harness.video_decoder.complete_next())

    state = harness.coordinator.play()

    assert state.playback_status is PlaybackStatus.BUFFERING
    assert len(harness.audio_decoder.pending_requests) == 1
    assert (
        harness.audio_decoder.pending_requests[0].timeline_range.start
        == Time(2, 96_000)
    )


def test_eos_requires_submitted_processed_and_idle_drain_together() -> None:
    harness = _linked_harness(duration=Time(1, 5))
    _prime_audio_playback(harness)
    assert harness.coordinator.state.all_output_submitted

    processed_but_active = harness.coordinator.accept_audio_device_observation(
        harness.device.set_processed_frames(harness.device.submitted_frame_count)
    )
    drained = harness.coordinator.accept_audio_device_observation(
        harness.device.drain()
    )

    assert processed_but_active.playback_status is PlaybackStatus.PLAYING
    assert drained.playback_status is PlaybackStatus.ENDED
    assert drained.position == Time(1, 5)


def test_seek_outside_ends_and_play_restarts_new_generation_from_zero() -> None:
    harness = _linked_harness(duration=Time.seconds(1))

    ended = harness.coordinator.seek(Time.seconds(5))
    restarted = harness.coordinator.play()

    assert ended.playback_status is PlaybackStatus.ENDED
    assert ended.visual_status is VisualStatus.OUTSIDE
    assert ended.position == Time.seconds(1)
    assert restarted.generation == ended.generation + 1
    assert restarted.position == Time.zero()
    assert restarted.requested_playing
    assert restarted.playback_status is PlaybackStatus.BUFFERING


def test_accepted_original_fallback_is_recorded_once() -> None:
    """A typed proxy fallback stays visible in the bounded diagnostic codes.

    The exact reason and binding stay on the delivered frame provenance; the run
    only gains one deduplicated code, so a long fallback period cannot grow the
    state or log every frame.
    """

    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.play()
    frame = harness.video_decoder.complete_next()
    source = PreviewDecodeSource(
        asset_id=frame.decode_sources[0].asset_id
        if frame.decode_sources
        else "asset-video",
        kind=DecodeSourceKind.ORIGINAL,
        media_revision="rev-fallback",
        decision=DecodeSourceDecision.ORIGINAL_FALLBACK,
        fallback_reason=DecodeFallbackReason.PROXY_GENERATING,
        decode_source_identity="original:asset-video:rev-fallback",
    )
    state = coordinator.accept_video_frame(
        replace(frame, decode_sources=(source,))
    )
    assert "video_decode_original_fallback" in state.diagnostics
    assert state.diagnostics.count("video_decode_original_fallback") == 1
    # A second fallback delivery does not append anything again.
    again = coordinator.accept_video_frame(
        replace(frame, label="fallback frame 2", decode_sources=(source,))
    )
    assert again.diagnostics.count("video_decode_original_fallback") == 1


def test_idle_with_pending_decode_is_underrun_not_eos() -> None:
    harness = _linked_harness()
    harness.coordinator.play()
    harness.coordinator.accept_video_frame(harness.video_decoder.complete_next())
    old_epoch = harness.coordinator.state.device_epoch

    state = harness.coordinator.accept_audio_device_observation(
        harness.device.idle()
    )

    assert state.playback_status is PlaybackStatus.BUFFERING
    assert state.device_epoch == old_epoch + 1
    assert "audio_output_underrun" in state.diagnostics
    assert state.playback_status is not PlaybackStatus.ENDED


def test_processed_duration_regression_clamps_and_discontinuity_rebuilds_epoch() -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)
    first = harness.coordinator.accept_audio_device_observation(
        harness.device.advance_frames(1_000)
    )
    regressed = harness.coordinator.accept_audio_device_observation(
        harness.device.set_raw_observation(
            Time(999, 48_000),
            state=AudioDeviceRunState.ACTIVE,
        )
    )
    old_epoch = regressed.device_epoch
    rebuilt = harness.coordinator.accept_audio_device_observation(
        harness.device.discontinue()
    )

    assert regressed.position == first.position == Time(1_000, 48_000)
    assert "audio_clock_regression_clamped" in regressed.diagnostics
    assert rebuilt.generation == regressed.generation
    assert rebuilt.device_epoch == old_epoch + 1
    assert rebuilt.playback_status is PlaybackStatus.BUFFERING
    assert "audio_clock_epoch_discontinuity" in rebuilt.diagnostics


def test_paused_epoch_ignores_late_progress_but_rebuilds_explicit_discontinuity() -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)
    harness.coordinator.accept_audio_device_observation(
        harness.device.advance_frames(1_000)
    )
    paused = harness.coordinator.pause()

    unchanged = harness.coordinator.accept_audio_device_observation(
        harness.device.set_raw_observation(
            Time(2_000, 48_000),
            state=AudioDeviceRunState.SUSPENDED,
        )
    )
    rebuilt = harness.coordinator.accept_audio_device_observation(
        harness.device.discontinue()
    )

    assert unchanged is paused
    assert unchanged.position == Time(1_000, 48_000)
    assert rebuilt.position == unchanged.position
    assert rebuilt.device_epoch == unchanged.device_epoch + 1
    assert rebuilt.playback_status is PlaybackStatus.PAUSED
    assert not rebuilt.requested_playing
    assert "audio_clock_epoch_discontinuity" in rebuilt.diagnostics


def test_inline_video_completion_does_not_restore_a_pending_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)
    coordinator = harness.coordinator
    original_request = harness.video_decoder.request

    def complete_inline(request: PreviewRequest) -> None:
        original_request(request)
        assert coordinator._video_request_pending == request
        coordinator.accept_video_frame(harness.video_decoder.complete_next())

    monkeypatch.setattr(harness.video_decoder, "request", complete_inline)
    state = coordinator.accept_audio_device_observation(
        harness.device.advance_frames(1_920)
    )
    assert state.video_time == Time(1, 25)
    assert state.visual_status is VisualStatus.FRAME
    assert state.frame is not None
    assert state.frame.presentation_time == Time(1, 25)
    assert coordinator._video_request_pending is None
    assert not coordinator._video_request_merged


def test_playback_keeps_inflight_same_source_sample_until_completion() -> None:
    scenario = make_composite_scenario(
        source_rate=FrameRate(16), edit_rate=FrameRate(25)
    )
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    coordinator = harness.coordinator
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.play()

    harness.clock.advance(Time(1, 25))
    coordinator.pump()
    first = harness.video_decoder.pending_request
    assert first is not None and first.timeline_time == Time(1, 25)
    count = len(harness.video_decoder.requests)

    harness.clock.advance(Time(1, 25))
    advanced = coordinator.pump()
    assert advanced.video_request is not None
    assert advanced.video_request.timeline_time == Time(2, 25)
    assert advanced.video_request.top_layer.sample_time == first.top_layer.sample_time
    assert harness.video_decoder.pending_request == first
    assert len(harness.video_decoder.requests) == count

    completed = coordinator.accept_video_frame(
        harness.video_decoder.complete_next(label="same sample")
    )
    assert coordinator._video_request_pending is None
    assert completed.frame is not None
    assert completed.frame.label == "same sample"

    harness.clock.advance(Time(1, 25))
    next_sample = coordinator.pump()
    assert next_sample.video_request is not None
    assert (
        next_sample.video_request.top_layer.sample_time
        != first.top_layer.sample_time
    )
    assert harness.video_decoder.pending_request == next_sample.video_request
    assert len(harness.video_decoder.requests) == count + 1

    seeked = coordinator.seek(Time(3, 5))
    assert seeked.generation != first.generation
    assert harness.video_decoder.pending_request == seeked.video_request
    stale = harness.video_decoder.frame_for(
        first, presentation_time=first.timeline_time, label="stale"
    )
    after_stale = coordinator.accept_video_frame(stale)
    assert after_stale.frame is None
    assert harness.video_decoder.pending_request == seeked.video_request


@pytest.mark.parametrize("freeze_before_delivery", [False, True])
def test_same_sample_completion_within_hard_budget_is_displayed(
    freeze_before_delivery: bool,
) -> None:
    scenario = make_composite_scenario(
        source_rate=FrameRate(16), edit_rate=FrameRate(25)
    )
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    coordinator = harness.coordinator
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.play()

    harness.clock.advance(Time(1, 25))
    coordinator.pump()
    original = harness.video_decoder.pending_request
    assert original is not None and original.timeline_time == Time(1, 25)
    harness.clock.advance(Time(7, 100))
    advanced = coordinator.pump()
    assert advanced.video_request is not None
    assert advanced.video_request.timeline_time == Time(2, 25)
    assert (
        advanced.video_request.top_layer.sample_time
        == original.top_layer.sample_time
    )
    assert harness.video_decoder.pending_request == original
    if freeze_before_delivery:
        waiting = coordinator._enter_hard_video_wait()
        assert waiting.playback_status is PlaybackStatus.BUFFERING
        assert harness.video_decoder.pending_request == original

    delivered = coordinator.accept_video_frame(
        harness.video_decoder.complete_next(label="bounded completion")
    )
    assert delivered.dropped_video_frames == 0
    assert delivered.visual_status is VisualStatus.FRAME
    assert delivered.frame is not None
    assert delivered.frame.label == "bounded completion"
    assert delivered.playback_status is PlaybackStatus.PLAYING
    assert harness.video_decoder.pending_request is None


@pytest.mark.parametrize("layer_count", [1, 2])
def test_slow_playback_request_survives_multiple_source_frames(
    layer_count: int,
) -> None:
    scenario = make_composite_scenario(
        source_rate=FrameRate(16), edit_rate=FrameRate(25)
    )
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    for index in range(1, layer_count):
        track = scenario.editor.add_track(
            track_id=f"overlay-{index}",
            name=f"Overlay {index}",
            kind=TrackKind.MEDIA,
        )
        scenario.editor.insert_media_clip(
            track_id=track.id,
            clip_id=f"overlay-clip-{index}",
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.zero(),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            conform=ConformPolicy.NEAREST_FRAME,
        )
    harness = _harness(scenario.project, scenario.timeline.id)
    coordinator = harness.coordinator
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.play()

    harness.clock.advance(Time(2, 25))
    coordinator.pump()
    first = harness.video_decoder.pending_request
    assert first is not None and first.timeline_time == Time(2, 25)

    # Crossing multiple source frames must not continually cancel a slow
    # composite while its Program-time lag is within the hard sync budget.
    harness.clock.advance(Time(2, 25))
    advanced = coordinator.pump()
    assert advanced.video_request is not None
    assert (
        advanced.video_request.top_layer.sample_time
        != first.top_layer.sample_time
    )
    assert harness.video_decoder.pending_request == first
    assert first not in harness.video_decoder.cancelled_requests
    delivered = coordinator.accept_video_frame(
        harness.video_decoder.complete_next(label="slow composite")
    )
    assert delivered.visual_status is VisualStatus.FRAME
    assert delivered.frame is not None
    assert delivered.frame.label == "slow composite"
    assert delivered.dropped_video_frames == 0

    harness.clock.advance(Time(1, 25))
    coordinator.pump()
    pending = harness.video_decoder.pending_request
    assert pending is not None
    harness.clock.advance(Time.seconds(1))
    coordinator.pump()
    assert pending in harness.video_decoder.cancelled_requests
    assert harness.video_decoder.pending_request != pending


def test_audio_master_reuses_one_source_frame_while_decode_is_inflight() -> None:
    scenario = make_composite_scenario(
        source_rate=FrameRate(25), edit_rate=FrameRate(25)
    )
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    coordinator = harness.coordinator
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.play()

    harness.clock.advance(Time(1, 25))
    coordinator.pump()
    first = harness.video_decoder.pending_request
    assert first is not None and first.top_layer.source_frame is not None

    harness.clock.advance(Time(1, 25))
    advanced = coordinator.pump()
    assert advanced.video_request is not None
    assert (
        advanced.video_request.top_layer.source_frame
        == first.top_layer.source_frame + 1
    )
    assert harness.video_decoder.pending_request == first


def test_displayed_frame_is_retained_while_successor_demand_is_pending() -> None:
    scenario = make_composite_scenario(source_rate=None)
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    coordinator = harness.coordinator
    current_request = coordinator.state.video_request
    assert current_request is not None
    coordinator.accept_video_frame(harness.video_decoder.complete_next(label="zero"))
    coordinator.play()
    future = AVPreviewFrame(
        generation=coordinator.state.generation,
        clip_id=current_request.clip_id,
        presentation_time=Time(2, 25),
        label="future",
    )
    held = coordinator.accept_video_frame(future)
    harness.clock.advance(Time(1, 25))
    before = coordinator.pump()
    harness.clock.advance(Time(1, 25))
    reached = coordinator.pump()

    assert held.frame is not None and held.frame.label == "zero"
    assert before.frame is not None and before.frame.label == "zero"
    assert reached.frame == future
    assert reached.visual_status is VisualStatus.FRAME

    # The successor demand for 4/25 is in flight and no newer frame is
    # buffered, so the displayed frame ages two frame intervals past its own
    # time. It is the stable frame and must not be reclassified as a late drop.
    harness.clock.advance(Time(2, 25))
    retained = coordinator.pump()
    assert retained.position == Time(4, 25)
    assert retained.visual_status is VisualStatus.FRAME
    assert retained.frame == future
    assert retained.dropped_video_frames == 0
    pending = harness.video_decoder.pending_request
    assert pending is not None and pending.timeline_time == Time(4, 25)

    # A frame older than the displayed one is superseded silently and does not
    # disturb the stable frame.
    stale = AVPreviewFrame(
        generation=coordinator.state.generation,
        clip_id=current_request.clip_id,
        presentation_time=Time.zero(),
        label="stale",
    )
    superseded = coordinator.accept_video_frame(stale)
    assert superseded.visual_status is VisualStatus.FRAME
    assert superseded.frame == future
    assert superseded.dropped_video_frames == 0

    # The pending authoritative 4/25 frame replaces the retained stable frame.
    replacement = coordinator.accept_video_frame(
        harness.video_decoder.complete_next(label="four")
    )
    assert replacement.visual_status is VisualStatus.FRAME
    assert replacement.frame is not None
    assert replacement.frame.presentation_time == Time(4, 25)
    assert replacement.dropped_video_frames == 0


def test_late_frame_inside_the_hard_budget_is_shown_with_its_real_time() -> None:
    scenario = make_composite_scenario(source_rate=None)
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    coordinator = harness.coordinator
    current_request = coordinator.state.video_request
    assert current_request is not None
    coordinator.accept_video_frame(harness.video_decoder.complete_next(label="zero"))
    coordinator.play()

    harness.clock.advance(Time(5, 25))
    stable = coordinator.pump()
    assert stable.frame is not None and stable.frame.label == "zero"
    assert stable.dropped_video_frames == 0

    # Two edit frames (80 ms) behind the clock is inside the hard sync budget.
    # The picture has a real Program time and the sound keeps running, so it is
    # displayed as a catch-up picture instead of blanking the monitor and
    # rebuilding the audio clock.
    late = AVPreviewFrame(
        generation=coordinator.state.generation,
        clip_id=current_request.clip_id,
        presentation_time=Time(3, 25),
        label="late",
    )
    caught_up = coordinator.accept_video_frame(late)
    assert caught_up.playback_status is PlaybackStatus.PLAYING
    assert caught_up.visual_status is VisualStatus.FRAME
    assert caught_up.frame is not None and caught_up.frame.label == "late"
    assert caught_up.frame.presentation_time == Time(3, 25)
    assert caught_up.dropped_video_frames == 0
    assert caught_up.late_video_frames == 1


def test_frame_outside_the_hard_budget_is_dropped_without_freezing_time() -> None:
    scenario = make_composite_scenario(source_rate=None)
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    coordinator = harness.coordinator
    current_request = coordinator.state.video_request
    assert current_request is not None
    coordinator.accept_video_frame(harness.video_decoder.complete_next(label="zero"))
    coordinator.play()

    harness.clock.advance(Time(8, 25))
    coordinator.pump()

    # Five edit frames (200 ms) behind is outside the hard budget: the picture
    # is not presented as current content. It is dropped, but the run keeps
    # playing and the master clock is untouched.
    stale = AVPreviewFrame(
        generation=coordinator.state.generation,
        clip_id=current_request.clip_id,
        presentation_time=Time(3, 25),
        label="stale",
    )
    dropped = coordinator.accept_video_frame(stale)
    assert dropped.playback_status is PlaybackStatus.PLAYING
    assert dropped.visual_status is VisualStatus.LOADING
    assert dropped.frame is None
    assert dropped.dropped_video_frames == 1
    assert dropped.late_video_frames == 0


def test_adjacent_video_hard_cut_never_shows_the_previous_clip_frame() -> None:
    project = _two_source_video_project()
    harness = _harness(project, project.timeline.id)
    coordinator = harness.coordinator
    first_request = coordinator.state.video_request
    assert first_request is not None and first_request.clip_id == "clip-a"
    coordinator.accept_video_frame(
        harness.video_decoder.complete_next(label="a-frame")
    )
    coordinator.play()

    # Cross the cut without delivering the clip-b frame. The clip-a frame is
    # not eligible for the clip-b demand and must not survive the boundary.
    harness.clock.advance(Time(26, 25))
    crossed = coordinator.pump()
    request = coordinator.state.video_request
    assert request is not None and request.clip_id == "clip-b"
    assert crossed.visual_status is VisualStatus.LOADING
    assert crossed.frame is None
    assert crossed.dropped_video_frames == 0

    second = harness.video_decoder.complete_next(label="b-frame")
    shown = coordinator.accept_video_frame(second)
    assert shown.visual_status is VisualStatus.FRAME
    assert shown.frame is not None and shown.frame.label == "b-frame"
    assert shown.dropped_video_frames == 0


def test_silent_video_stall_enters_waiting_and_freezes_position() -> None:
    harness = _single_video_clip_harness(duration=Time.seconds(5))
    coordinator = harness.coordinator
    request = coordinator.state.video_request
    assert request is not None
    coordinator.accept_video_frame(harness.video_decoder.complete_next(label="n"))
    playing = coordinator.play()
    assert playing.playback_status is PlaybackStatus.PLAYING
    assert playing.clock_kind is PlaybackClockKind.MONOTONIC
    assert playing.frame is not None and playing.frame.label == "n"

    frame = coordinator.edit_rate.frame_duration
    # A normal one-frame wait keeps the stable frame and stays in playback; the
    # successor demand is in flight but the displayed frame does not impersonate
    # new content.
    harness.clock.advance(frame)
    brief = coordinator.pump()
    assert brief.playback_status is PlaybackStatus.PLAYING
    assert brief.visual_status is VisualStatus.FRAME
    assert brief.frame is not None and brief.frame.label == "n"
    assert brief.dropped_video_frames == 0

    # The successor demand never returns. A video-only run has no audio device
    # epoch and must not manufacture one: while the pipeline is merely silent
    # the clock keeps running and the stale picture is dropped with an explicit
    # ``video_stall`` diagnostic instead of freezing time.
    stalled = brief
    steps = 0
    while stalled.playback_status is PlaybackStatus.PLAYING and steps < 60:
        harness.clock.advance(frame)
        stalled = coordinator.pump()
        steps += 1
        if "video_stall" in stalled.diagnostics:
            break

    assert stalled.playback_status is PlaybackStatus.PLAYING
    assert stalled.visual_status is VisualStatus.LOADING
    assert stalled.frame is None
    assert stalled.requested_playing is True
    assert "video_stall" in stalled.diagnostics
    # The clock was never frozen by the video deficit.
    assert stalled.position > brief.position

    # Only a deficit that persists past the recovery window reaches the heavier
    # waiting boundary.
    while stalled.playback_status is PlaybackStatus.PLAYING and steps < 120:
        harness.clock.advance(frame)
        stalled = coordinator.pump()
        steps += 1

    assert stalled.playback_status is PlaybackStatus.BUFFERING
    assert stalled.visual_status is VisualStatus.LOADING
    assert stalled.frame is None
    assert stalled.requested_playing is True
    assert "hard_video_rebuffer" in stalled.diagnostics

    # The audio device epoch is untouched and no silence was fabricated.
    assert harness.device.effects == ()
    assert harness.audio_decoder.requests == ()

    frozen = stalled.position
    assert frozen > Time(1, 5)
    # The explainable confirmation position does not advance while waiting.
    harness.clock.advance(Time.seconds(1))
    waiting = coordinator.pump()
    assert waiting.playback_status is PlaybackStatus.BUFFERING
    assert waiting.position == frozen
    assert waiting.frame is None


def test_silent_video_stall_recovers_on_new_authoritative_frame() -> None:
    harness = _single_video_clip_harness(duration=Time.seconds(5))
    coordinator = harness.coordinator
    coordinator.accept_video_frame(harness.video_decoder.complete_next(label="n"))
    coordinator.play()
    frame = coordinator.edit_rate.frame_duration

    stalled = coordinator.state
    for _ in range(60):
        harness.clock.advance(frame)
        stalled = coordinator.pump()
        if stalled.playback_status is PlaybackStatus.BUFFERING:
            break

    assert stalled.playback_status is PlaybackStatus.BUFFERING
    assert stalled.frame is None
    frozen = stalled.position
    pending = harness.video_decoder.pending_request
    assert pending is not None

    # The authoritative frame for the frozen demand resumes the same run from
    # the frozen position without a second clock or an audio epoch.
    resumed = coordinator.accept_video_frame(
        harness.video_decoder.complete_next(label="m")
    )
    assert resumed.playback_status is PlaybackStatus.PLAYING
    assert resumed.visual_status is VisualStatus.FRAME
    assert resumed.frame is not None and resumed.frame.label == "m"
    assert resumed.position == frozen
    assert harness.device.effects == ()


def test_hard_video_lag_rebuffers_audio_without_changing_rate() -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)
    old_epoch = harness.coordinator.state.device_epoch
    old_rate = harness.device.output_spec.sample_rate

    harness.coordinator.accept_audio_device_observation(
        harness.device.set_processed_frames(6_240)
    )
    # A silent video pipeline first only loses its picture: time and sound keep
    # running with the same audio epoch.
    harness.clock.advance(Time.seconds(1))
    hinted = harness.coordinator.accept_audio_device_observation(
        harness.device.set_processed_frames(9_600)
    )
    assert hinted.device_epoch == old_epoch
    assert hinted.playback_status is PlaybackStatus.PLAYING
    assert "video_stall" in hinted.diagnostics
    # Only after the full recovery window does the heavier boundary rebuild the
    # audio epoch.
    harness.clock.advance(Time.seconds(2))
    state = harness.coordinator.accept_audio_device_observation(
        harness.device.set_processed_frames(11_520)
    )

    assert state.device_epoch == old_epoch + 1
    assert state.playback_status is PlaybackStatus.BUFFERING
    assert "hard_video_rebuffer" in state.diagnostics
    assert harness.device.output_spec.sample_rate == old_rate


def test_transient_video_deficit_never_rebuilds_the_audio_epoch() -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)
    coordinator = harness.coordinator
    old_epoch = coordinator.state.device_epoch
    request = coordinator.state.video_request
    assert request is not None

    # The video pipeline keeps delivering, but each picture is one to three
    # edit frames behind. Time and sound must keep running with the same
    # audio epoch for the whole deficit.
    frames = 0
    for index in range(1, 7):
        harness.clock.advance(Time(1, 25))
        state = coordinator.accept_audio_device_observation(
            harness.device.set_processed_frames(index * 2_000)
        )
        if "hard_video_rebuffer" in state.diagnostics:
            break
        pending = harness.video_decoder.pending_request
        if pending is None:
            continue
        delivered = AVPreviewFrame(
            generation=state.generation,
            clip_id=pending.clip_id,
            presentation_time=pending.timeline_time,
            label=f"late-{index}",
        )
        state = coordinator.accept_video_frame(delivered)
        frames += 1
        assert state.device_epoch == old_epoch
        assert state.playback_status is PlaybackStatus.PLAYING

    assert frames >= 4
    assert coordinator.state.device_epoch == old_epoch
    assert "hard_video_rebuffer" not in coordinator.state.diagnostics
    assert "audio_output_underrun" not in coordinator.state.diagnostics


def test_low_high_watermarks_refill_without_exceeding_queue_cap() -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)
    coordinator = harness.coordinator
    assert len(harness.audio_decoder.requests) == 1
    assert coordinator.state.buffered_until == Time(1, 4)

    request = coordinator.state.video_request
    assert request is not None
    coordinator.accept_video_frame(
        AVPreviewFrame(
            coordinator.state.generation,
            request.clip_id,
            Time(1, 25),
            "frame-1",
        )
    )
    coordinator.accept_audio_device_observation(
        harness.device.set_processed_frames(2_400)
    )
    assert len(harness.audio_decoder.requests) == 1

    coordinator.accept_video_frame(
        AVPreviewFrame(
            coordinator.state.generation,
            request.clip_id,
            Time(1, 5),
            "frame-5",
        )
    )
    refilling = coordinator.accept_audio_device_observation(
        harness.device.set_processed_frames(9_600)
    )

    assert len(harness.audio_decoder.requests) == 2
    assert refilling.pending_audio_work
    assert refilling.audio_request is not None
    assert refilling.audio_request.timeline_range.end == Time(9, 20)
    assert refilling.audio_request.timeline_range.end - refilling.position <= Time(1, 2)


def test_device_write_failure_enters_error_and_retry_builds_new_generation() -> None:
    harness = _linked_harness()
    project_before = create_project_semantic_snapshot(harness.project)
    harness.coordinator.play()
    harness.coordinator.accept_video_frame(harness.video_decoder.complete_next())
    harness.device.fail_next(
        "write",
        code="audio_output_io_failed",
        message="injected write failure",
    )
    failed = harness.coordinator.accept_pcm_buffered(
        harness.audio_decoder.complete_next()
    )
    old_generation = failed.generation
    old_epoch = failed.device_epoch
    retried = harness.coordinator.retry()

    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.error is not None
    assert failed.error.kind is PlaybackErrorKind.AUDIO_DEVICE
    assert failed.error.code == "audio_output_io_failed"
    assert retried.generation == old_generation + 1
    assert retried.device_epoch == old_epoch + 1
    assert retried.requested_playing
    assert retried.playback_status is PlaybackStatus.BUFFERING
    assert create_project_semantic_snapshot(harness.project) == project_before


def test_pause_in_error_state_revokes_requested_playing_and_preserves_error() -> None:
    harness = _linked_harness()
    harness.coordinator.play()
    harness.coordinator.accept_video_frame(harness.video_decoder.complete_next())
    harness.device.fail_next(
        "write",
        code="audio_output_io_failed",
        message="injected write failure",
    )
    failed = harness.coordinator.accept_pcm_buffered(
        harness.audio_decoder.complete_next()
    )
    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.requested_playing is True
    assert failed.error is not None

    paused = harness.coordinator.pause()
    assert paused.playback_status is PlaybackStatus.ERROR
    assert paused.requested_playing is False
    assert paused.error == failed.error

    retried = harness.coordinator.retry()
    assert retried.playback_status is not PlaybackStatus.ERROR
    assert retried.requested_playing is False


def test_malformed_inner_pcm_identity_fails_before_any_block_is_accepted() -> None:
    harness = _linked_harness()
    harness.coordinator.play()
    harness.coordinator.accept_video_frame(harness.video_decoder.complete_next())
    result = harness.audio_decoder.complete_next()
    malformed = replace(
        result,
        blocks=(
            replace(
                result.blocks[0],
                device_epoch=result.blocks[0].device_epoch + 1,
            ),
            *result.blocks[1:],
        ),
    )

    failed = harness.coordinator.accept_pcm_buffered(malformed)

    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.error is not None
    assert failed.error.kind is PlaybackErrorKind.PLAYBACK
    assert failed.error.code == "playback_buffer_identity_mismatch"
    assert harness.device.accepted_blocks == ()


def test_reset_failure_stops_old_epoch_and_enters_structured_error() -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)
    old_epoch = harness.coordinator.state.device_epoch
    harness.device.fail_next(
        "reset",
        code="audio_output_open_failed",
        message="injected reset failure",
    )

    failed = harness.coordinator.seek(Time.seconds(1))

    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.error is not None
    assert failed.error.kind is PlaybackErrorKind.AUDIO_DEVICE
    assert failed.error.code == "audio_output_open_failed"
    assert ("stop", old_epoch) in harness.device.effects


def test_begin_refresh_port_failure_enters_structured_error() -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)
    harness.device.fail_next(
        "suspend",
        code="audio_output_io_failed",
        message="injected suspend failure",
    )

    failed = harness.coordinator._begin_refresh()

    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.visual_status is VisualStatus.ERROR
    assert failed.error is not None
    assert failed.error.kind is PlaybackErrorKind.AUDIO_DEVICE
    assert failed.error.code == "audio_output_io_failed"
    assert failed.error.generation == failed.generation
    assert failed.error.device_epoch == failed.device_epoch
    assert failed.requested_playing is True

    # _complete_refresh MUST retain ERROR, not silently recover or clear error
    completed = harness.coordinator._complete_refresh(harness.coordinator.program)
    assert completed.playback_status is PlaybackStatus.ERROR
    assert completed.visual_status is VisualStatus.ERROR
    assert completed.error is not None
    assert completed.error.code == "audio_output_io_failed"
    assert completed.error.generation == completed.generation
    assert completed.error.device_epoch == completed.device_epoch
    assert completed.requested_playing is True
    assert completed.device_state is AudioDeviceRunState.STOPPED

    # Only explicit retry() clears error and restores playback
    retried = harness.coordinator.retry()
    assert retried.playback_status in (
        PlaybackStatus.PLAYING,
        PlaybackStatus.BUFFERING,
    )
    assert retried.error is None
    assert retried.requested_playing is True


def test_begin_refresh_port_exception_enters_caught_error() -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)

    def explode_stop(*, device_epoch: int) -> None:
        raise RuntimeError("injected stop explosion")

    harness.device.stop = explode_stop  # type: ignore[assignment]

    failed = harness.coordinator._begin_refresh()

    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.visual_status is VisualStatus.ERROR
    assert failed.error is not None
    assert failed.error.kind is PlaybackErrorKind.PLAYBACK
    assert failed.error.code == "preview_playback_port_exception"


def test_refresh_preserves_existing_error_until_explicit_retry() -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)
    harness.coordinator.accept_error(
        PlaybackError(
            generation=harness.coordinator.state.generation,
            device_epoch=harness.coordinator.state.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_target_not_addressable",
            message="injected media target error",
        )
    )
    assert harness.coordinator.state.playback_status is PlaybackStatus.ERROR
    assert harness.coordinator.state.error is not None
    assert harness.coordinator.state.error.code == "media_target_not_addressable"
    assert harness.coordinator.state.requested_playing is True

    # 1. Begin refresh while already in error: retains error and increments generation
    begun = harness.coordinator._begin_refresh()
    assert begun.playback_status is PlaybackStatus.ERROR
    assert begun.visual_status is VisualStatus.ERROR
    assert begun.error is not None
    assert begun.error.code == "media_target_not_addressable"
    assert begun.error.generation == begun.generation
    assert begun.error.device_epoch == begun.device_epoch
    assert begun.requested_playing is True

    # 2. Complete refresh with freshly admitted program: still retains error
    completed = harness.coordinator._complete_refresh(harness.coordinator.program)
    assert completed.playback_status is PlaybackStatus.ERROR
    assert completed.visual_status is VisualStatus.ERROR
    assert completed.error is not None
    assert completed.error.code == "media_target_not_addressable"
    assert completed.error.generation == completed.generation
    assert completed.error.device_epoch == completed.device_epoch
    assert completed.requested_playing is True
    assert completed.device_state is AudioDeviceRunState.STOPPED

    # 3. Only explicit retry() clears error and restores playback
    retried = harness.coordinator.retry()
    assert retried.playback_status in (
        PlaybackStatus.PLAYING,
        PlaybackStatus.BUFFERING,
    )
    assert retried.error is None
    assert retried.requested_playing is True


def test_retry_during_refresh_pending_paused_intent_executes_once_on_fresh_program() -> None:
    """When paused and retry() is called once while refresh is pending, paused intent is preserved."""
    harness = _linked_harness()
    _prime_audio_playback(harness)
    harness.coordinator.pause()
    assert harness.coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert harness.coordinator.state.requested_playing is False
    assert harness.coordinator.state.device_epoch > 0
    init_gen = harness.coordinator.state.generation

    # 1. Port failure during _begin_refresh
    harness.device.fail_next(
        "stop",
        code="audio_output_io_failed",
        message="injected stop failure",
    )
    failed = harness.coordinator._begin_refresh()
    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.error is not None
    assert failed.error.code == "audio_output_io_failed"
    assert failed.requested_playing is False
    pending_gen = failed.generation
    assert pending_gen == init_gen + 1
    assert harness.video_decoder.pending_request is None
    assert len(harness.audio_decoder.pending_requests) == 0

    # 2. User clicks Retry ONCE while refresh is pending:
    # Must preserve paused intent (requested_playing=False per PM-REQ-080) and issue no requests on old program
    during_pending = harness.coordinator.retry()
    assert during_pending.playback_status is PlaybackStatus.ERROR
    assert during_pending.error is not None
    assert during_pending.error.code == "audio_output_io_failed"
    assert during_pending.requested_playing is False
    assert harness.video_decoder.pending_request is None
    assert len(harness.audio_decoder.pending_requests) == 0

    # 3. Fresh Program arrives: queued retry executes automatically, user does not need to click again!
    completed = harness.coordinator._complete_refresh(harness.coordinator.program)
    assert completed.playback_status is PlaybackStatus.PAUSED
    assert completed.error is None
    assert completed.requested_playing is False
    fresh_gen = completed.generation
    assert fresh_gen > pending_gen
    assert completed.device_state is AudioDeviceRunState.STOPPED
    assert harness.video_decoder.pending_request is not None
    assert harness.video_decoder.pending_request.generation == fresh_gen


def test_retry_during_refresh_pending_playing_intent_executes_once_on_fresh_program() -> None:
    """When playing and retry() is called once while refresh is pending, playing intent is preserved."""
    harness = _linked_harness()
    _prime_audio_playback(harness)
    assert harness.coordinator.state.playback_status is PlaybackStatus.PLAYING
    assert harness.coordinator.state.requested_playing is True
    init_gen = harness.coordinator.state.generation

    # 1. Port failure during _begin_refresh
    harness.device.fail_next(
        "suspend",
        code="audio_output_io_failed",
        message="injected suspend failure",
    )
    failed = harness.coordinator._begin_refresh()
    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.error is not None
    assert failed.error.code == "audio_output_io_failed"
    assert failed.requested_playing is True
    pending_gen = failed.generation
    assert pending_gen == init_gen + 1
    assert harness.video_decoder.pending_request is None
    assert len(harness.audio_decoder.pending_requests) == 0

    # 2. User clicks Retry ONCE while refresh is pending:
    # Must preserve playing intent (requested_playing=True) and issue no requests on old program
    during_pending = harness.coordinator.retry()
    assert during_pending.playback_status is PlaybackStatus.ERROR
    assert during_pending.error is not None
    assert during_pending.error.code == "audio_output_io_failed"
    assert during_pending.requested_playing is True
    assert harness.video_decoder.pending_request is None
    assert len(harness.audio_decoder.pending_requests) == 0

    # 3. Fresh Program arrives: queued retry executes automatically without second click!
    completed = harness.coordinator._complete_refresh(harness.coordinator.program)
    assert completed.playback_status in (
        PlaybackStatus.PLAYING,
        PlaybackStatus.BUFFERING,
    )
    assert completed.error is None
    assert completed.requested_playing is True
    fresh_gen = completed.generation
    assert fresh_gen > pending_gen
    assert harness.video_decoder.pending_request is not None
    assert harness.video_decoder.pending_request.generation == fresh_gen

    # 4. Old results from pending generation are stale and rejected
    stale_frame = AVPreviewFrame(
        generation=pending_gen,
        clip_id="clip-video-left",
        presentation_time=Time.zero(),
        label="stale-old-program",
    )
    assert harness.coordinator.accept_video_frame(stale_frame) is completed


def test_refresh_preserves_error_without_retry_until_explicit_retry_on_fresh_program() -> None:
    """When user does not retry during pending, ERROR is preserved across fresh program until explicit retry."""
    harness = _linked_harness()
    _prime_audio_playback(harness)
    init_gen = harness.coordinator.state.generation

    # 1. Port failure during _begin_refresh
    harness.device.fail_next(
        "suspend",
        code="audio_output_io_failed",
        message="injected suspend failure",
    )
    failed = harness.coordinator._begin_refresh()
    assert failed.playback_status is PlaybackStatus.ERROR
    pending_gen = failed.generation

    # 2. Complete refresh without any retry called: ERROR is preserved on fresh program
    completed = harness.coordinator._complete_refresh(harness.coordinator.program)
    assert completed.playback_status is PlaybackStatus.ERROR
    assert completed.error is not None
    assert completed.error.code == "audio_output_io_failed"
    fresh_gen = completed.generation
    assert fresh_gen > pending_gen
    assert completed.error.generation == fresh_gen

    # 3. Explicit retry after fresh program clears error and restores playback
    retried = harness.coordinator.retry()
    assert retried.playback_status in (
        PlaybackStatus.PLAYING,
        PlaybackStatus.BUFFERING,
    )
    assert retried.error is None
    assert retried.generation > fresh_gen
    assert harness.video_decoder.pending_request is not None
    assert harness.video_decoder.pending_request.generation == retried.generation


def test_attach_audio_ports_completes_first_audio_refresh() -> None:
    """An empty stack that gains its first A/V clip plays without a reopen."""
    coordinator, video_decoder, audio_program, source_revisions = (
        _first_audio_refresh_scenario()
    )
    initial_generation = coordinator.state.generation
    assert coordinator.state.clock_kind is PlaybackClockKind.MONOTONIC

    pending = coordinator._begin_refresh()
    device = FakeAudioDevice()
    audio_decoder = FakeAudioDecoder()
    coordinator._attach_audio_ports(
        audio_device=device,
        audio_decoder=audio_decoder,
    )
    state = coordinator._complete_refresh(
        audio_program,
        source_revisions=source_revisions,
    )

    # The accepted owner keeps its monotonic identity; no replacement stack and
    # no reset generation/device epoch.
    assert state.generation > initial_generation
    assert state.generation > pending.generation
    assert state.device_epoch == pending.device_epoch == 0
    assert state.clock_kind is PlaybackClockKind.AUDIO_DEVICE
    assert state.error is None
    assert coordinator._audio_device is device
    assert coordinator._audio_decoder is audio_decoder

    buffering = coordinator.play()
    assert buffering.error is None
    assert buffering.playback_status is PlaybackStatus.BUFFERING
    assert len(audio_decoder.requests) == 1

    coordinator.accept_video_frame(video_decoder.complete_next())
    playing = coordinator.accept_pcm_buffered(audio_decoder.complete_next())
    assert playing.error is None
    assert playing.playback_status is PlaybackStatus.PLAYING
    assert ("start", playing.device_epoch) in device.effects

    advanced = coordinator.accept_audio_device_observation(
        device.advance_frames(4_800)
    )
    assert advanced.error is None
    assert advanced.position == Time(4_800, 48_000)

    # Attaching is one-shot: a repeated refresh can never create a second
    # device or a second worker binding.
    with pytest.raises(RuntimeError, match="already owns audio ports"):
        coordinator._attach_audio_ports(
            audio_device=FakeAudioDevice(),
            audio_decoder=FakeAudioDecoder(),
        )

    coordinator.close()
    assert device.effects[-1][0] == "close"


def test_attach_audio_ports_without_device_keeps_device_error() -> None:
    """A missing output device is never replaced by silent playback."""
    coordinator, _video_decoder, audio_program, source_revisions = (
        _first_audio_refresh_scenario()
    )

    coordinator._begin_refresh()
    coordinator._attach_audio_ports(
        audio_device=None,
        audio_decoder=FakeAudioDecoder(),
    )
    state = coordinator._complete_refresh(
        audio_program,
        source_revisions=source_revisions,
    )
    assert state.clock_kind is PlaybackClockKind.AUDIO_DEVICE
    assert state.error is None

    failed = coordinator.play()

    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.error is not None
    assert failed.error.kind is PlaybackErrorKind.AUDIO_DEVICE
    assert failed.error.code == "audio_output_device_missing"


def test_retry_during_refresh_pending_cancelled_by_pause_keeps_error() -> None:
    """Pause during refresh pending revokes queued retry: ERROR is retained, paused is kept, and no decode dispatched."""
    harness = _linked_harness()
    _prime_audio_playback(harness)
    init_gen = harness.coordinator.state.generation

    # 1. Port failure during _begin_refresh -> ERROR state
    harness.device.fail_next(
        "suspend",
        code="audio_output_io_failed",
        message="injected suspend failure",
    )
    failed = harness.coordinator._begin_refresh()
    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.error is not None
    assert failed.error.code == "audio_output_io_failed"
    pending_gen = failed.generation
    assert pending_gen == init_gen + 1

    # 2. Retry called while refresh is pending: queues retry intent
    harness.coordinator.retry()
    assert harness.coordinator.state.playback_status is PlaybackStatus.ERROR
    assert getattr(harness.coordinator, "_retry_pending", False) is True

    # 3. User / system calls pause(): MUST revoke queued retry and clear requested_playing
    paused = harness.coordinator.pause()
    assert paused.playback_status is PlaybackStatus.ERROR
    assert paused.requested_playing is False
    assert getattr(harness.coordinator, "_retry_pending", False) is False

    # 4. Fresh Program completes: ERROR is retained, paused is kept, no decode dispatched!
    completed = harness.coordinator._complete_refresh(harness.coordinator.program)
    assert completed.playback_status is PlaybackStatus.ERROR
    assert completed.error is not None
    assert completed.error.code == "audio_output_io_failed"
    assert completed.requested_playing is False
    assert completed.device_state is AudioDeviceRunState.STOPPED
    assert harness.video_decoder.pending_request is None
    assert len(harness.audio_decoder.pending_requests) == 0


def test_current_decoder_error_is_terminal_but_project_remains_read_only() -> None:
    harness = _linked_harness()
    before = create_project_semantic_snapshot(harness.project)
    harness.coordinator.play()
    current = harness.coordinator.state

    failed = harness.coordinator.accept_error(
        PlaybackError(
            generation=current.generation,
            device_epoch=current.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_decode_failed",
            message="injected decode failure",
        )
    )

    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.error is not None
    assert failed.error.code == "media_decode_failed"
    assert create_project_semantic_snapshot(harness.project) == before


def test_playback_failure_handoff_keeps_phase_and_discards_terminal_late_typed_results() -> None:
    harness = _linked_harness()
    events: list[dict[str, object]] = []
    harness.coordinator._set_playback_failure_observer(
        lambda **event: events.append(event)
    )
    current = harness.coordinator.play()

    failed = harness.coordinator._accept_error_from_source(
        PlaybackError(
            generation=current.generation,
            device_epoch=current.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_decode_failed",
            message="RAW worker message",
        ),
        "audio_worker",
    )
    assert failed.playback_status is PlaybackStatus.ERROR
    assert len(events) == 1
    assert events[0]["phase"] == "audio_worker"
    assert events[0]["error"].code == "media_decode_failed"
    assert events[0]["exception"] is None

    harness.coordinator._accept_caught_exception_from_source(
        RuntimeError("RAW terminal message"),
        "audio_worker",
        terminal_late=True,
    )
    assert len(events) == 2
    assert events[1]["terminal_late"] is True
    assert events[1]["error"] is None

    retried = harness.coordinator.retry()
    stale = harness.coordinator._accept_error_from_source(
        PlaybackError(
            generation=current.generation,
            device_epoch=current.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_decode_failed",
            message="STALE",
        ),
        "audio_worker",
    )
    assert stale is retried
    assert len(events) == 2


def test_fatal_device_state_is_structured_error_without_silent_fallback() -> None:
    harness = _linked_harness()
    _prime_audio_playback(harness)
    old_epoch = harness.coordinator.state.device_epoch
    assert harness.device.queued_blocks

    failed = harness.coordinator.accept_audio_device_observation(
        harness.device.fatal()
    )

    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.error is not None
    assert failed.error.kind is PlaybackErrorKind.AUDIO_DEVICE
    assert failed.error.code == "audio_output_fatal"
    assert failed.clock_kind is PlaybackClockKind.AUDIO_DEVICE
    assert failed.device_epoch == old_epoch + 1
    assert harness.device.queued_blocks == ()


def test_seek_and_close_discard_stale_pcm_frame_error_and_finished_events() -> None:
    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.play()
    old_video = harness.video_decoder.complete_next()
    old_pcm = harness.audio_decoder.complete_next()
    old_state = coordinator.state

    sought = coordinator.seek(Time.seconds(1))
    stale_error = PlaybackError(
        generation=old_state.generation,
        device_epoch=old_state.device_epoch,
        kind=PlaybackErrorKind.MEDIA,
        code="stale",
        message="stale result",
    )
    stale_finished = PlaybackWorkerFinished(
        generation=old_state.generation,
        device_epoch=old_state.device_epoch,
        kind=PlaybackWorkerKind.AUDIO,
    )

    assert coordinator.accept_video_frame(old_video) is sought
    assert coordinator.accept_pcm_buffered(old_pcm) is sought
    assert coordinator.accept_error(stale_error) is sought
    assert coordinator.accept_worker_finished(stale_finished) is sought
    assert harness.device.queued_blocks == ()

    before_close_generation = coordinator.state.generation
    closed = coordinator.close()
    assert closed.playback_status is PlaybackStatus.CLOSED
    assert closed.generation == before_close_generation + 1
    assert harness.audio_decoder.retained_tasks == 0
    assert harness.video_decoder.retained_tasks == 0
    assert harness.device.queued_blocks == ()
    assert coordinator.accept_pcm_buffered(old_pcm) is closed
    with pytest.raises(RuntimeError, match="closed"):
        coordinator.play()


def test_video_decoder_close_failure_retries_only_remaining_close_steps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = _linked_harness()
    events: list[str] = []
    cancel_calls = {"audio": 0, "video": 0}
    video_failures = 1
    audio_cancel = harness.audio_decoder.cancel
    video_cancel = harness.video_decoder.cancel
    audio_close = harness.audio_decoder.close
    video_close = harness.video_decoder.close
    device_close = harness.device.close

    def cancel_audio(*, generation: int) -> None:
        cancel_calls["audio"] += 1
        audio_cancel(generation=generation)

    def cancel_video(*, generation: int) -> None:
        cancel_calls["video"] += 1
        video_cancel(generation=generation)

    def close_audio() -> None:
        events.append("audio_decoder")
        audio_close()

    def close_video() -> None:
        nonlocal video_failures
        events.append("video_decoder")
        if video_failures:
            video_failures -= 1
            raise RuntimeError("injected video decoder close failure")
        video_close()

    def close_device() -> None:
        events.append("audio_device")
        device_close()

    monkeypatch.setattr(harness.audio_decoder, "cancel", cancel_audio)
    monkeypatch.setattr(harness.video_decoder, "cancel", cancel_video)
    monkeypatch.setattr(harness.audio_decoder, "close", close_audio)
    monkeypatch.setattr(harness.video_decoder, "close", close_video)
    monkeypatch.setattr(harness.device, "close", close_device)

    with pytest.raises(RuntimeError, match="video decoder"):
        harness.coordinator.close()

    assert harness.coordinator.state.playback_status is not PlaybackStatus.CLOSED
    assert events == ["audio_decoder", "video_decoder"]

    closed = harness.coordinator.close()

    assert closed.playback_status is PlaybackStatus.CLOSED
    assert events == [
        "audio_decoder",
        "video_decoder",
        "video_decoder",
        "audio_device",
    ]
    assert cancel_calls == {"audio": 1, "video": 1}


def test_audio_device_close_failure_does_not_repeat_completed_decoder_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = _linked_harness()
    events: list[str] = []
    device_failures = 1
    audio_close = harness.audio_decoder.close
    video_close = harness.video_decoder.close
    device_close = harness.device.close

    def close_audio() -> None:
        events.append("audio_decoder")
        audio_close()

    def close_video() -> None:
        events.append("video_decoder")
        video_close()

    def close_device() -> None:
        nonlocal device_failures
        events.append("audio_device")
        if device_failures:
            device_failures -= 1
            raise RuntimeError("injected audio device close failure")
        device_close()

    monkeypatch.setattr(harness.audio_decoder, "close", close_audio)
    monkeypatch.setattr(harness.video_decoder, "close", close_video)
    monkeypatch.setattr(harness.device, "close", close_device)

    with pytest.raises(RuntimeError, match="audio device"):
        harness.coordinator.close()

    assert harness.coordinator.state.playback_status is not PlaybackStatus.CLOSED
    assert events == ["audio_decoder", "video_decoder", "audio_device"]

    closed = harness.coordinator.close()

    assert closed.playback_status is PlaybackStatus.CLOSED
    assert events == [
        "audio_decoder",
        "video_decoder",
        "audio_device",
        "audio_device",
    ]


def test_partial_close_blocks_transport_and_completed_close_is_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    harness = _linked_harness()
    close_calls = {"audio": 0, "video": 0, "device": 0}
    audio_failures = 1
    audio_close = harness.audio_decoder.close
    video_close = harness.video_decoder.close
    device_close = harness.device.close

    def close_audio() -> None:
        nonlocal audio_failures
        close_calls["audio"] += 1
        if audio_failures:
            audio_failures -= 1
            raise RuntimeError("injected audio decoder close failure")
        audio_close()

    def close_video() -> None:
        close_calls["video"] += 1
        video_close()

    def close_device() -> None:
        close_calls["device"] += 1
        device_close()

    monkeypatch.setattr(harness.audio_decoder, "close", close_audio)
    monkeypatch.setattr(harness.video_decoder, "close", close_video)
    monkeypatch.setattr(harness.device, "close", close_device)

    with pytest.raises(RuntimeError, match="audio decoder"):
        harness.coordinator.close()

    partial = harness.coordinator.state
    assert partial.playback_status is not PlaybackStatus.CLOSED
    for operation in (
        harness.coordinator.play,
        harness.coordinator.pause,
        lambda: harness.coordinator.seek(Time.zero()),
        harness.coordinator.refresh,
        harness.coordinator.retry,
        harness.coordinator.pump,
    ):
        with pytest.raises(RuntimeError, match="closing"):
            operation()

    closed = harness.coordinator.close()
    calls_after_close = close_calls.copy()
    closed_again = harness.coordinator.close()

    assert closed.playback_status is PlaybackStatus.CLOSED
    assert closed_again is closed
    assert close_calls == calls_after_close == {"audio": 2, "video": 1, "device": 1}


def test_seek_uses_nearest_edit_frame_and_negative_seek_is_structured_error() -> None:
    harness = _linked_harness()

    aligned = harness.coordinator.seek(Time(3, 100))
    invalid = harness.coordinator.seek(Time(-1, 100))

    assert aligned.position == Time(1, 25)
    assert invalid.playback_status is PlaybackStatus.ERROR
    assert invalid.error is not None
    assert invalid.error.kind is PlaybackErrorKind.CORE
    assert invalid.error.code == "invalid_time"


def test_initial_position_defaults_to_zero() -> None:
    harness = _linked_harness()
    assert harness.coordinator.state.position == Time.zero()
    assert harness.coordinator.state.playback_status is PlaybackStatus.PAUSED


def test_initial_position_requests_target_directly_without_initial_zero() -> None:
    target = Time.seconds(2)
    harness = _linked_harness(initial_position=target)

    # State starts directly at the target position
    assert harness.coordinator.state.position == target
    assert harness.coordinator.state.video_time == target
    assert harness.coordinator.state.playback_status is PlaybackStatus.PAUSED

    # The first video decode request must be for target (2s), NEVER 0s!
    request = harness.video_decoder.pending_request
    assert request is not None
    assert request.timeline_time == target
    assert len(harness.video_decoder.requests) == 1
    assert harness.video_decoder.requests[0].timeline_time == target


def test_initial_position_rejects_negative_and_type_error() -> None:
    clock = FakePlaybackClock()
    scenario = make_composite_av_clip_scenario(source_rate=None, video_bound=True, audio_bound=True)
    program = evaluate_full_program(
        scenario.project,
        correlation=ProgramInputCorrelation(
            "session-preview-test",
            scenario.project.id,
            scenario.project.sequence.id,
            scenario.timeline.id,
            0,
            create_project_semantic_snapshot(scenario.project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)

    with pytest.raises(ValueError, match="initial_position must not be negative"):
        AVPreviewCoordinator(
            program=program,
            clock=clock,
            initial_position=Time(-1, 1),
        )

    with pytest.raises(TypeError, match="initial_position must be a Time"):
        AVPreviewCoordinator(
            program=program,
            clock=clock,
            initial_position=1.5,  # type: ignore[arg-type]
        )


def test_initial_position_aligns_to_edit_rate() -> None:
    # 25fps sequence: Time(3, 100) (0.03s) aligns to frame 1 (0.04s, Time(1, 25))
    harness = _linked_harness(initial_position=Time(3, 100))
    assert harness.coordinator.state.position == Time(1, 25)
    assert harness.coordinator.state.video_time == Time(1, 25)


def test_initial_position_at_or_beyond_eos_is_clamped_and_ended() -> None:
    # 4s duration: target >= 4s clamps to 4s and enters ENDED + OUTSIDE
    harness_eos = _linked_harness(duration=Time.seconds(4), initial_position=Time.seconds(4))
    assert harness_eos.coordinator.state.position == Time.seconds(4)
    assert harness_eos.coordinator.state.playback_status is PlaybackStatus.ENDED
    assert harness_eos.coordinator.state.visual_status is VisualStatus.OUTSIDE
    assert harness_eos.video_decoder.pending_request is None

    harness_beyond = _linked_harness(duration=Time.seconds(4), initial_position=Time.seconds(10))
    assert harness_beyond.coordinator.state.position == Time.seconds(4)
    assert harness_beyond.coordinator.state.playback_status is PlaybackStatus.ENDED
    assert harness_beyond.coordinator.state.visual_status is VisualStatus.OUTSIDE
    assert harness_beyond.video_decoder.pending_request is None


def _linked_harness(
    *,
    duration: Time = Time.seconds(4),
    initial_position: Time = Time.zero(),
) -> _Harness:
    scenario = make_composite_av_clip_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        duration=duration,
    )
    return _harness(scenario.project, scenario.timeline.id, initial_position=initial_position)


def _harness(
    project,
    timeline_id: str,
    *,
    initial_position: Time = Time.zero(),
) -> _Harness:
    clock = FakePlaybackClock()
    device = FakeAudioDevice()
    audio_decoder = FakeAudioDecoder()
    video_decoder = FakeVideoDecoder()
    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "session-preview-test",
            project.id,
            project.sequence.id,
            timeline_id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    source_revisions = {
        dependency.source.asset_id: 1
        for dependency in program.source_dependencies
    }
    coordinator = AVPreviewCoordinator(
        program=program,
        clock=clock,
        audio_device=device,
        audio_decoder=audio_decoder,
        video_decoder=video_decoder,
        initial_position=initial_position,
        source_revisions=source_revisions,
    )
    return _Harness(
        coordinator=coordinator,
        project=project,
        clock=clock,
        device=device,
        audio_decoder=audio_decoder,
        video_decoder=video_decoder,
    )


def _first_audio_refresh_scenario() -> tuple[
    AVPreviewCoordinator,
    FakeVideoDecoder,
    ProgramEvaluationSuccess,
    dict[str, int],
]:
    """Open an empty Program without audio ports, then add its A/V clip."""
    scenario = make_composite_av_clip_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        video_presentation_offset=Time.zero(),
        duration=Time.seconds(1),
    )
    scenario.editor.remove_clip("clip-video-left")
    empty_program = _evaluated_program(scenario.project)
    assert AVPreviewCoordinator.describe_program(empty_program)[2] is False
    video_decoder = FakeVideoDecoder()
    coordinator = AVPreviewCoordinator(
        program=empty_program,
        clock=FakePlaybackClock(),
        video_decoder=video_decoder,
    )
    assert coordinator.state.playback_status is PlaybackStatus.ENDED
    insert_av_clip(
        scenario.editor,
        video_track_id=scenario.video_track.id,
        audio_track_id=scenario.audio_track.id,
        asset_id=scenario.asset.id,
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(1)),
        video_clip_id="clip-video-first",
        audio_clip_id="clip-audio-first",
        link_id="link-first",
    )
    audio_program = _evaluated_program(scenario.project)
    assert AVPreviewCoordinator.describe_program(audio_program)[2] is True
    source_revisions = {
        dependency.source.asset_id: 1
        for dependency in audio_program.source_dependencies
    }
    return coordinator, video_decoder, audio_program, source_revisions


def _evaluated_program(project) -> ProgramEvaluationSuccess:
    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "session-preview-test",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    return program


def _prime_audio_playback(harness: _Harness) -> None:
    harness.coordinator.play()
    if harness.video_decoder.pending_request is not None:
        harness.coordinator.accept_video_frame(harness.video_decoder.complete_next())
    assert harness.audio_decoder.pending_requests
    harness.coordinator.accept_pcm_buffered(harness.audio_decoder.complete_next())
    assert harness.coordinator.state.playback_status is PlaybackStatus.PLAYING


def _single_video_clip_harness(*, duration: Time = Time.seconds(1)) -> _Harness:
    scenario = make_composite_scenario(source_rate=None)
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), duration),
    )
    return _harness(scenario.project, scenario.timeline.id)


def test_play_start_prefills_one_same_source_lookahead() -> None:
    harness = _single_video_clip_harness()
    coordinator = harness.coordinator
    current = coordinator.state.video_request
    assert current is not None
    assert harness.video_decoder.pending_request == current
    # A paused demand never prefetches.
    assert harness.video_decoder.pending_prefetch == ()

    coordinator.play()

    window = harness.video_decoder.pending_prefetch
    assert window
    assert window == harness.video_decoder.prefetched_requests[-len(window):]
    assert len(window) == coordinator.tuning.video_lookahead_frames
    frame = coordinator.edit_rate.frame_duration
    for index, lookahead in enumerate(window, start=1):
        assert lookahead.clip_id == current.clip_id
        assert lookahead.top_layer.asset_id == current.top_layer.asset_id
        assert lookahead.top_layer.stream_id == current.top_layer.stream_id
        assert lookahead.top_layer.binding == current.top_layer.binding
        assert (
            lookahead.top_layer.source_revision
            == current.top_layer.source_revision
        )
        assert lookahead.timeline_time == Time.seconds(
            current.timeline_time.to_fraction() + frame.to_fraction() * index
        )
    assert len(harness.video_decoder.prefetched_requests) == len(window)


def test_pause_issues_no_further_lookahead() -> None:
    harness = _single_video_clip_harness()
    coordinator = harness.coordinator
    coordinator.play()
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.pump()
    issued = len(harness.video_decoder.prefetched_requests)
    assert issued >= 1

    coordinator.pause()
    for _ in range(4):
        coordinator.pump()

    assert len(harness.video_decoder.prefetched_requests) == issued


def test_lookahead_stops_at_program_end() -> None:
    harness = _single_video_clip_harness(duration=Time(1, 25))
    coordinator = harness.coordinator
    assert coordinator.state.video_request is not None
    assert coordinator.state.video_request.timeline_time == Time.zero()

    coordinator.play()

    # One edit frame of material leaves no future frame to decode ahead.
    assert harness.video_decoder.pending_prefetch == ()
    assert harness.video_decoder.prefetched_requests == ()


def test_lookahead_never_crosses_into_an_adjacent_clip() -> None:
    scenario = make_composite_av_clip_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        duration=Time.seconds(1),
    )
    scenario.editor.insert_av_clip(
        video_track_id=scenario.video_track.id,
        audio_track_id=scenario.audio_track.id,
        asset_id=scenario.asset.id,
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(1),
        asset_source_range=TimeRange(Time.seconds(3), Time.seconds(1)),
        video_clip_id="clip-video-next",
        audio_clip_id="clip-audio-next",
        link_id="link-next",
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    coordinator = harness.coordinator
    coordinator.seek(Time(24, 25))
    coordinator.play()

    assert coordinator.state.video_request is not None
    assert coordinator.state.video_request.clip_id == "clip-video-left"
    # The next edit frame belongs to a different Clip: the lookahead window
    # ends there instead of guessing the neighbour.
    assert harness.video_decoder.pending_prefetch == ()


def test_lookahead_frame_does_not_replace_the_current_frame_until_due() -> None:
    harness = _single_video_clip_harness()
    coordinator = harness.coordinator
    current = coordinator.state.video_request
    assert current is not None
    coordinator.accept_video_frame(harness.video_decoder.complete_next(label="current"))
    coordinator.play()
    window = harness.video_decoder.pending_prefetch
    assert window
    lookahead = window[0]

    prefetched = harness.video_decoder.frame_for(
        lookahead,
        presentation_time=lookahead.timeline_time,
        label="prefetched",
    )
    held = coordinator.accept_video_frame(prefetched)

    assert held.frame is not None and held.frame.label == "current"
    assert held.video_request is not None
    assert held.video_request.timeline_time == current.timeline_time
    assert len(coordinator._video_frames) <= coordinator._MAX_BUFFERED_VIDEO_FRAMES

    harness.clock.advance(coordinator.edit_rate.frame_duration)
    reached = coordinator.pump()

    assert reached.frame is not None and reached.frame.label == "prefetched"


def test_generation_change_clears_lookahead_and_cancels_prefetch() -> None:
    harness = _single_video_clip_harness()
    coordinator = harness.coordinator
    coordinator.play()
    old_window = harness.video_decoder.pending_prefetch
    assert old_window

    coordinator.seek(Time(1, 5))

    # The whole replaced window is cancelled, not just its first frame.
    for request in old_window:
        assert (
            request in harness.video_decoder.cancelled_speculative_requests
        )
    new_window = harness.video_decoder.pending_prefetch
    assert new_window
    assert all(
        request.generation != old_window[0].generation for request in new_window
    )
    assert new_window[0].timeline_time == (
        Time(1, 5) + coordinator.edit_rate.frame_duration
    )


def test_execution_window_is_bounded_and_recompiles_across_playback() -> None:
    """The Preview playhead consumes a short window, never a growing one."""

    from movix.app.av_preview import _PREVIEW_PREWARM_LEAD, _PREVIEW_WINDOW_HORIZON

    harness = _single_video_clip_harness(duration=Time.seconds(5))
    coordinator = harness.coordinator
    horizon = max(
        _PREVIEW_WINDOW_HORIZON,
        _PREVIEW_PREWARM_LEAD + coordinator.edit_rate.frame_duration,
    )
    coordinator.play()
    coordinator.accept_video_frame(harness.video_decoder.complete_next())

    first = coordinator._program_projection.window
    assert first.range is not None
    assert first.range.duration <= horizon

    harness.clock.advance(Time.seconds(2))
    coordinator.pump()

    second = coordinator._program_projection.window
    assert second.range is not None
    assert second.range.start > first.range.start
    assert second.range.duration <= horizon
    assert second.range.end <= coordinator.duration
    request = coordinator.state.video_request
    assert request is not None
    assert request.timeline_time >= second.range.start


def _count_window_compiles(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    import movix.app.av_preview as av_preview

    calls: list[int] = []
    real = av_preview.compile_program_execution_window

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(
        av_preview,
        "compile_program_execution_window",
        counting,
    )
    return calls


def _drive_monotonic_playback(harness: _Harness, steps: int) -> None:
    coordinator = harness.coordinator
    frame = coordinator.edit_rate.frame_duration
    for _ in range(steps):
        harness.clock.advance(frame)
        coordinator.pump()
        if harness.video_decoder.pending_request is not None:
            coordinator.accept_video_frame(
                harness.video_decoder.complete_next()
            )


def test_window_reuses_one_compile_for_per_frame_playback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Per-frame playback inside the window must not recompile the window."""

    compiles = _count_window_compiles(monkeypatch)
    harness = _single_video_clip_harness(duration=Time.seconds(10))
    coordinator = harness.coordinator
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.play()
    coordinator.pump()
    baseline = len(compiles)

    # 12 frames is well inside horizon - reserve (~18 frames at 25 fps).
    _drive_monotonic_playback(harness, 12)

    assert coordinator.state.position > Time.zero()
    assert len(compiles) == baseline


def test_window_compile_count_stays_far_below_playback_ticks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A long Program recompiles a bounded number of times, not per tick."""

    compiles = _count_window_compiles(monkeypatch)
    harness = _single_video_clip_harness(duration=Time.seconds(20))
    coordinator = harness.coordinator
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.play()
    coordinator.pump()
    baseline = len(compiles)

    ticks = 150  # 6 seconds at 25 fps
    _drive_monotonic_playback(harness, ticks)

    recompiles = len(compiles) - baseline
    assert coordinator.state.position >= Time.seconds(5)
    assert recompiles >= 2
    assert recompiles <= 12
    assert recompiles * 4 < ticks


def test_window_recompiles_only_near_the_forward_edge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compiles = _count_window_compiles(monkeypatch)
    harness = _single_video_clip_harness(duration=Time.seconds(10))
    coordinator = harness.coordinator
    baseline = len(compiles)
    frame = coordinator.edit_rate.frame_duration

    # Walk one frame at a time and count how many positions force a new window.
    for index in range(0, 100):
        position = Time.frames(index, coordinator.edit_rate)
        coordinator._window_position = position
        coordinator._ensure_window(position)
    recompiles = len(compiles) - baseline
    assert recompiles >= 4
    assert recompiles <= 8


def test_window_always_covers_lookahead_and_audio_prefill(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _count_window_compiles(monkeypatch)
    harness = _single_video_clip_harness(duration=Time.seconds(10))
    coordinator = harness.coordinator
    duration = coordinator.duration
    frame = coordinator.edit_rate.frame_duration
    reserve = max(coordinator.tuning.high_watermark, frame)

    for index in range(0, 120, 3):
        position = Time.frames(index, coordinator.edit_rate)
        coordinator._window_position = position
        coordinator._ensure_window(position)
        window = coordinator._program_projection.window
        assert window.range is not None
        assert window.range.start <= max(Time.zero(), position - frame)
        assert window.range.end >= min(position + reserve, duration)
        # The next-frame lookahead is always inside the window.
        assert window.video_samples_at(position + frame) or (
            position + frame >= duration
        )


def test_seek_does_not_reuse_the_previous_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compiles = _count_window_compiles(monkeypatch)
    harness = _single_video_clip_harness(duration=Time.seconds(10))
    coordinator = harness.coordinator
    first_window = coordinator._program_projection.window
    assert first_window.range is not None
    before = len(compiles)

    coordinator.seek(Time(1, 2))

    after = len(compiles)
    assert after > before
    seek_window = coordinator._program_projection.window
    assert seek_window is not first_window
    assert seek_window.range is not None
    assert seek_window.range.start <= Time(1, 2)
    assert seek_window.range.end >= Time(1, 2)


def test_audio_fill_crosses_a_window_boundary_without_losing_contributions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.program._evaluation_support import (
        add_asset,
        add_track,
        audio_binding,
        insert_audio,
        insert_video,
        make_project,
        video_binding,
    )

    compiles = _count_window_compiles(monkeypatch)
    project = make_project()
    add_asset(
        project,
        asset_id="av",
        video_id="v",
        audio_id="a",
        video_binding=video_binding(0, 0),
        audio_binding=audio_binding(0, 0),
    )
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="av",
        stream_id="v",
        clip_id="clip-v",
        at=Time.zero(),
        duration=Time.seconds(10),
    )
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="av",
        stream_id="a",
        clip_id="clip-a1",
        at=Time.zero(),
        duration=Time.seconds(10),
    )
    add_track(project, "a2", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a2",
        asset_id="av",
        stream_id="a",
        clip_id="clip-a2",
        at=Time.zero(),
        duration=Time.seconds(10),
    )
    harness = _harness(project, project.timeline.id)
    coordinator = harness.coordinator
    _prime_audio_playback(harness)
    baseline = len(compiles)
    frame = coordinator.edit_rate.frame_duration

    seen_clip_ids: list[tuple[str, ...]] = []
    last_range_end: Time | None = None
    for _ in range(12):  # 3 seconds of audio in 0.25 s steps
        coordinator.accept_audio_device_observation(
            harness.device.advance_frames(12_000)
        )
        while harness.audio_decoder.pending_requests:
            request = harness.audio_decoder.pending_requests[0]
            seen_clip_ids.append(
                tuple(value.clip_id for value in request.contributions)
            )
            if last_range_end is not None:
                # PCM output ranges must stay contiguous across the boundary.
                assert request.timeline_range.start == last_range_end
            last_range_end = request.timeline_range.end
            coordinator.accept_pcm_buffered(
                harness.audio_decoder.complete_next()
            )
        if harness.video_decoder.pending_request is not None:
            coordinator.accept_video_frame(
                harness.video_decoder.complete_next()
            )
        window = coordinator._program_projection.window
        position = coordinator.state.position
        assert window.range is not None
        assert window.range.contains(position)
        assert window.range.end >= min(position + frame, coordinator.duration)

    recompiles = len(compiles) - baseline
    assert recompiles >= 2
    assert recompiles <= 6
    assert seen_clip_ids
    assert all(set(ids) == {"clip-a1", "clip-a2"} for ids in seen_clip_ids)
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING
    assert coordinator.state.position >= Time.seconds(2)


def test_forward_audio_query_keeps_current_video_and_lookahead_covered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A forward audio cursor must not push the window past the playhead."""

    compiles = _count_window_compiles(monkeypatch)
    harness = _single_video_clip_harness(duration=Time.seconds(10))
    coordinator = harness.coordinator
    playhead = Time(3, 5)  # 0.60 s
    audio_cursor = Time(4, 5)  # 0.80 s
    coordinator._window_position = playhead
    coordinator._ensure_window()
    first = coordinator._program_projection.window
    assert first.range is not None
    baseline = len(compiles)
    frame = coordinator.edit_rate.frame_duration

    coordinator._resolve_audio_at(audio_cursor)

    assert len(compiles) == baseline
    window = coordinator._program_projection.window
    assert window is first
    assert window.range is not None
    assert window.range.contains(playhead)
    assert window.range.contains(playhead + frame)
    assert (
        coordinator._program_projection.resolve_video_request(
            playhead,
            generation=1,
        )
        is not None
    )
    assert (
        coordinator._program_projection.resolve_video_request(
            playhead + frame,
            generation=1,
        )
        is not None
    )


def test_interleaved_video_and_audio_queries_do_not_oscillate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compiles = _count_window_compiles(monkeypatch)
    harness = _single_video_clip_harness(duration=Time.seconds(10))
    coordinator = harness.coordinator
    playhead = Time(3, 5)
    coordinator._window_position = playhead
    coordinator._ensure_window()
    baseline = len(compiles)
    frame = coordinator.edit_rate.frame_duration
    audio_cursor = playhead + Time(1, 5)  # 0.80 s, inside the prefill target

    for _ in range(4):
        coordinator._resolve_visual(playhead)
        coordinator._resolve_audio_at(audio_cursor)
        coordinator._resolve_visual(playhead + frame)
        coordinator._resolve_audio_at(audio_cursor)
        coordinator._has_future_audio(playhead)

    assert len(compiles) == baseline
    window = coordinator._program_projection.window
    assert window.range is not None
    assert window.range.contains(audio_cursor)
    assert window.range.contains(playhead + frame)


def test_forward_query_extends_only_the_right_edge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compiles = _count_window_compiles(monkeypatch)
    harness = _single_video_clip_harness(duration=Time.seconds(10))
    coordinator = harness.coordinator
    playhead = Time(3, 5)
    coordinator._window_position = playhead
    coordinator._ensure_window()
    before = coordinator._program_projection.window
    assert before.range is not None
    baseline = len(compiles)
    frame = coordinator.edit_rate.frame_duration
    reserve = max(coordinator.tuning.high_watermark, frame)

    # A query well beyond the current right edge must still keep the playhead
    # inside the compiled range.
    far_cursor = Time(3, 2)  # 1.50 s
    coordinator._ensure_window(far_cursor)

    assert len(compiles) > baseline
    window = coordinator._program_projection.window
    assert window.range is not None
    left = max(Time.zero(), playhead - frame)
    from movix.app.av_preview import _PREVIEW_PREWARM_LEAD

    horizon = max(Time(1, 1), reserve + frame, _PREVIEW_PREWARM_LEAD + frame)
    assert window.range.start <= left
    assert window.range.contains(playhead)
    assert window.range.contains(far_cursor)
    # The right edge follows the playhead horizon (extended only to include the
    # cursor); it is never ``cursor + high-watermark``.
    assert window.range.end <= left + horizon
    assert window.range.end < far_cursor + reserve


def test_window_capacity_stays_within_the_bounded_horizon(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _count_window_compiles(monkeypatch)
    harness = _single_video_clip_harness(duration=Time.seconds(10))
    coordinator = harness.coordinator
    frame = coordinator.edit_rate.frame_duration
    reserve = max(coordinator.tuning.high_watermark, frame)
    from movix.app.av_preview import _PREVIEW_PREWARM_LEAD

    horizon = max(Time(1, 1), reserve + frame, _PREVIEW_PREWARM_LEAD + frame)

    for index in range(0, 120, 5):
        playhead = Time.frames(index, coordinator.edit_rate)
        coordinator._window_position = playhead
        coordinator._ensure_window()
        window = coordinator._program_projection.window
        assert window.range is not None
        assert window.range.duration <= horizon
        assert window.range.end <= coordinator.duration
        assert window.range.contains(playhead)


def test_audio_prefill_target_uses_playhead_not_cursor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    compiles = _count_window_compiles(monkeypatch)
    harness = _single_video_clip_harness(duration=Time.seconds(10))
    coordinator = harness.coordinator
    playhead = Time(3, 5)
    frame = coordinator.edit_rate.frame_duration
    reserve = max(coordinator.tuning.high_watermark, frame)
    coordinator._window_position = playhead
    coordinator._ensure_window()
    window = coordinator._program_projection.window
    assert window.range is not None
    baseline = len(compiles)

    # The prefill target is playhead + high-watermark, not cursor + another
    # high-watermark: querying at the cursor must reuse the same window.
    cursor = playhead + coordinator.tuning.high_watermark
    coordinator._ensure_window(cursor)

    assert len(compiles) == baseline
    assert coordinator._program_projection.window is window
    assert window.range.start <= playhead - frame
    assert window.range.end >= min(playhead + reserve, coordinator.duration)

def test_coordinator_passes_execution_window_sample_to_video_decoder() -> None:
    from movix.program import ProgramExecutionWindowVideoSample

    recorded_requests: list[Any] = []
    recorded_prefetches: list[Any] = []
    recorded_prewarms: list[Any] = []

    class RecordingVideoDecoder:
        def request(self, request: Any) -> None:
            recorded_requests.append(request)

        def prefetch(self, requests: Any) -> None:
            recorded_prefetches.append(tuple(requests))

        def prewarm(self, request: Any) -> None:
            recorded_prewarms.append(request)

        def cancel(self, *, generation: int) -> None:
            pass

        def close(self) -> None:
            pass

    harness = _single_video_clip_harness(duration=Time.seconds(5))
    harness.coordinator._video_decoder = RecordingVideoDecoder()
    harness.coordinator.seek(Time.zero())

    assert len(recorded_requests) >= 1
    req = recorded_requests[-1]
    sample = req.top_layer.window_sample
    assert isinstance(sample, ProgramExecutionWindowVideoSample)
    assert sample.program_time == Time.zero()
    assert sample.video.clip_id == req.clip_id

    # Now play to trigger lookahead prefetch
    harness.coordinator.play()
    assert len(recorded_prefetches) >= 1
    window = recorded_prefetches[-1]
    assert window
    pre_req = window[0]
    pre_sample = pre_req.top_layer.window_sample
    assert isinstance(pre_sample, ProgramExecutionWindowVideoSample)
    assert pre_sample.program_time == harness.coordinator.edit_rate.frame_duration
    assert pre_sample.video.clip_id == pre_req.clip_id


def _two_source_video_project(*, second_at: Time = Time.seconds(1)):
    from tests.program._evaluation_support import (
        add_asset,
        add_track,
        insert_video,
        make_project,
        video_binding,
    )

    binding = video_binding(0, 0)
    project = make_project()
    add_asset(project, asset_id="a", video_id="v-a", video_binding=binding)
    add_asset(project, asset_id="b", video_id="v-b", video_binding=binding)
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="a",
        stream_id="v-a",
        clip_id="clip-a",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    insert_video(
        project,
        track_id="v1",
        asset_id="b",
        stream_id="v-b",
        clip_id="clip-b",
        at=second_at,
        duration=Time.seconds(1),
    )
    return project


def test_cross_source_cut_prewarm_targets_the_next_clip_while_playing() -> None:
    project = _two_source_video_project()
    harness = _harness(project, project.timeline.id)
    coordinator = harness.coordinator

    # Paused: no speculative work at all.
    assert harness.video_decoder.pending_prewarm is None

    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.play()
    harness.clock.advance(Time(1, 5))
    state = coordinator.pump()

    assert state.playback_status is PlaybackStatus.PLAYING
    prewarm = harness.video_decoder.pending_prewarm
    assert prewarm is not None
    assert prewarm.clip_id == "clip-b"
    assert prewarm.timeline_time == Time.seconds(1)
    assert prewarm.generation == coordinator._generation


def test_cut_prewarm_is_cleared_on_seek_and_generation_change() -> None:
    from movix.app.playback_fakes import FakeVideoDecoder

    project = _two_source_video_project()
    harness = _harness(project, project.timeline.id)
    coordinator = harness.coordinator
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.play()
    harness.clock.advance(Time(1, 5))
    coordinator.pump()
    assert harness.video_decoder.pending_prewarm is not None

    previous_generation = coordinator._generation
    previous_prewarm = harness.video_decoder.pending_prewarm
    coordinator.seek(Time.zero())

    assert coordinator._generation != previous_generation
    assert (
        previous_prewarm
        in harness.video_decoder.cancelled_speculative_requests
    )
    current = harness.video_decoder.pending_prewarm
    if current is not None:
        assert current.generation == coordinator._generation
    assert isinstance(harness.video_decoder, FakeVideoDecoder)


def test_cut_prewarm_is_cleared_when_the_playhead_reaches_the_next_clip() -> None:
    project = _two_source_video_project()
    harness = _harness(project, project.timeline.id)
    coordinator = harness.coordinator
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.play()
    harness.clock.advance(Time(1, 5))
    coordinator.pump()
    assert harness.video_decoder.pending_prewarm is not None

    # Cross the cut: the authoritative demand becomes clip-b and the prewarm
    # has no further target in the bounded window.
    harness.clock.advance(Time(1, 1))
    coordinator.pump()

    request = harness.video_decoder.pending_request
    assert request is not None and request.clip_id == "clip-b"
    assert harness.video_decoder.pending_prewarm is None


def test_scrub_demand_allows_a_temporary_picture_and_release_asks_for_exact() -> None:
    harness = _single_video_clip_harness(duration=Time.seconds(5))
    coordinator = harness.coordinator

    scrubbing = coordinator.seek(Time(2, 5), scrub=True)
    assert scrubbing.video_request is not None
    assert scrubbing.video_request.approximate_scrub is True

    # The temporary picture keeps its real Program time and is never called
    # exact.
    temporary = replace(
        harness.video_decoder.complete_next(label="near"),
        exact=False,
    )
    shown = coordinator.accept_video_frame(temporary)
    assert shown.visual_status is VisualStatus.FRAME
    assert shown.frame is not None and shown.frame.label == "near"
    assert shown.frame.exact is False
    assert shown.frame.presentation_time == Time(2, 5)

    # Release asks for the exact final frame on the same scrub path: no device
    # reset, no second clock, and the demand is not approximate.
    released = coordinator.seek(Time(2, 5), scrub=True, approximate=False)
    assert released.device_epoch == scrubbing.device_epoch
    assert released.generation == scrubbing.generation + 1
    assert released.video_request is not None
    assert released.video_request.approximate_scrub is False

    exact = coordinator.accept_video_frame(
        harness.video_decoder.complete_next(label="exact")
    )
    assert exact.visual_status is VisualStatus.FRAME
    assert exact.frame is not None and exact.frame.label == "exact"
    assert exact.frame.exact is True


def test_a_temporary_picture_never_answers_an_exact_demand() -> None:
    harness = _single_video_clip_harness(duration=Time.seconds(5))
    coordinator = harness.coordinator
    paused = coordinator.state
    assert paused.video_request is not None
    assert paused.video_request.approximate_scrub is False

    temporary = replace(
        harness.video_decoder.complete_next(label="near"),
        exact=False,
    )
    ignored = coordinator.accept_video_frame(temporary)
    assert ignored.frame is None
    assert ignored.visual_status is VisualStatus.LOADING
    assert coordinator._video_request_pending is not None

    # A temporary picture that arrives after the interaction ended is dropped
    # even when a demand with the same identity is still outstanding.
    assert coordinator.state.frame is None


def test_exact_frame_wins_over_a_temporary_picture_at_the_same_time() -> None:
    harness = _single_video_clip_harness(duration=Time.seconds(5))
    coordinator = harness.coordinator
    coordinator.seek(Time(1, 5), scrub=True)
    exact_request = coordinator.state.video_request
    assert exact_request is not None
    near = replace(
        harness.video_decoder.complete_next(label="near"),
        exact=False,
    )
    first = coordinator.accept_video_frame(near)
    assert first.frame is not None and first.frame.exact is False

    exact = harness.video_decoder.frame_for(
        exact_request,
        presentation_time=exact_request.timeline_time,
        label="exact",
    )
    replaced = coordinator.accept_video_frame(exact)
    assert replaced.frame is not None
    assert replaced.frame.label == "exact"
    assert replaced.frame.exact is True


# ── repeated-clock-work dedupe (2026-11-11) ─────────────────────────────────
#
# The audio master clock is observed on every scheduler wakeup, but a Program
# frame can only change at the edit-rate boundary. The coordinator must not
# resolve the Program, its bounded lookahead or the cut prewarm again while the
# accepted position stays inside the same Program frame, and it must still
# issue the newest demand once the frame advances.


def _play_linked_audio_run(harness: "_Harness") -> AVPreviewCoordinator:
    coordinator = harness.coordinator
    coordinator.play()
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.accept_pcm_buffered(
        harness.audio_decoder.complete_next(marker_byte=7)
    )
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING
    return coordinator


def _complete_all_audio(harness: "_Harness") -> None:
    coordinator = harness.coordinator
    while harness.audio_decoder.pending_requests:
        coordinator.accept_pcm_buffered(
            harness.audio_decoder.complete_next(marker_byte=7)
        )


def _advance_playing_clock(
    harness: "_Harness",
    frames: int,
) -> AVPreviewState:
    """Advance the fake device by ``frames`` while keeping PCM submitted."""

    _complete_all_audio(harness)
    return harness.coordinator.accept_audio_device_observation(
        harness.device.advance_frames(frames)
    )


def _count_projection_resolutions(monkeypatch) -> dict[str, int]:
    """Count the expensive Program projection work of the preview owner."""

    from movix.app import _program_preview as projection_module

    counts = {"resolve": 0, "request": 0, "lookahead": 0, "prewarm": 0}
    original_resolve = AVPreviewCoordinator._resolve_visual
    original_request = (
        projection_module._ProgramPreviewProjection.resolve_video_request
    )
    original_lookaheads = (
        projection_module._ProgramPreviewProjection.resolve_video_lookaheads
    )
    original_prewarm = (
        projection_module._ProgramPreviewProjection.resolve_video_cut_prewarm
    )

    def resolve_visual(self, *args, **kwargs):
        counts["resolve"] += 1
        return original_resolve(self, *args, **kwargs)

    def resolve_video_request(self, *args, **kwargs):
        counts["request"] += 1
        return original_request(self, *args, **kwargs)

    def resolve_video_lookaheads(self, *args, **kwargs):
        counts["lookahead"] += 1
        return original_lookaheads(self, *args, **kwargs)

    def resolve_video_cut_prewarm(self, *args, **kwargs):
        counts["prewarm"] += 1
        return original_prewarm(self, *args, **kwargs)

    monkeypatch.setattr(
        AVPreviewCoordinator, "_resolve_visual", resolve_visual
    )
    monkeypatch.setattr(
        projection_module._ProgramPreviewProjection,
        "resolve_video_request",
        resolve_video_request,
    )
    monkeypatch.setattr(
        projection_module._ProgramPreviewProjection,
        "resolve_video_lookaheads",
        resolve_video_lookaheads,
    )
    monkeypatch.setattr(
        projection_module._ProgramPreviewProjection,
        "resolve_video_cut_prewarm",
        resolve_video_cut_prewarm,
    )
    return counts


def test_clock_observations_inside_one_program_frame_do_not_re_resolve(
    monkeypatch,
) -> None:
    harness = _linked_harness()
    coordinator = _play_linked_audio_run(harness)
    requests_before = len(harness.video_decoder.requests)
    prefetch_before = len(harness.video_decoder.prefetched_requests)
    prewarm_before = len(harness.video_decoder.prewarmed_requests)
    frame_time = coordinator.state.video_time
    # One warm-up observation may still recompile the bounded execution window
    # the first time the playhead moves; everything after it is the repeated
    # work this contract is about.
    _advance_playing_clock(harness, 480)
    counts = _count_projection_resolutions(monkeypatch)

    # 25 fps edit rate on a 48 kHz device: one Program frame is 1920 frames.
    # Two more 10 ms observations end at 30 ms, inside that frame.
    for _ in range(2):
        state = _advance_playing_clock(harness, 480)
        assert state.video_time == frame_time
        assert state.playback_status is PlaybackStatus.PLAYING

    assert coordinator.state.position == Time(3, 100)
    # The demand, its bounded lookahead and the cut prewarm cannot change while
    # the accepted position stays inside one Program frame, so the Program is
    # not projected again.
    assert counts == {"resolve": 0, "request": 0, "lookahead": 0, "prewarm": 0}
    assert len(harness.video_decoder.requests) == requests_before
    assert len(harness.video_decoder.prefetched_requests) == prefetch_before
    assert len(harness.video_decoder.prewarmed_requests) == prewarm_before


def test_crossing_a_program_frame_resolves_the_newest_demand_once(
    monkeypatch,
) -> None:
    harness = _linked_harness()
    coordinator = _play_linked_audio_run(harness)
    counts = _count_projection_resolutions(monkeypatch)

    # Several Program frames pass in one observation: the Program is resolved
    # exactly once, and that resolution is the newest Program instant.
    state = _advance_playing_clock(harness, 8_160)

    assert state.video_time == Time(4, 25)
    assert counts["resolve"] == 1
    assert counts["lookahead"] == 1
    assert counts["prewarm"] == 1
    assert len(harness.video_decoder.requests) == 2
    assert harness.video_decoder.requests[-1].timeline_time == state.video_time


def test_a_delivery_after_a_skipped_resolution_promotes_the_frame() -> None:
    harness = _linked_harness()
    coordinator = _play_linked_audio_run(harness)
    _advance_playing_clock(harness, 480)
    _advance_playing_clock(harness, 480)
    _advance_playing_clock(harness, 8_160)

    # The dedupe must not leave an accepted delivery stuck in LOADING: the
    # selection key carries the delivery serial, not only the demand value.
    accepted = coordinator.accept_video_frame(
        harness.video_decoder.complete_next(label="advanced")
    )
    assert accepted.visual_status is VisualStatus.FRAME
    assert accepted.frame is not None
    assert accepted.frame.label == "advanced"
    assert accepted.frame.presentation_time == accepted.video_time


def test_decode_source_refresh_keeps_the_demand_and_the_picture() -> None:
    harness = _linked_harness()
    coordinator = _play_linked_audio_run(harness)
    _advance_playing_clock(harness, 480)
    demand = coordinator.state.video_request
    frame = coordinator.state.frame
    assert demand is not None and frame is not None

    # A proxy becoming ready keeps the demand value identical: the refresh must
    # not clear the accepted picture, cancel the run or replace the demand with
    # a different Program instant.
    refreshed = coordinator.refresh_decode_source()

    assert refreshed.playback_status is PlaybackStatus.PLAYING
    assert refreshed.video_request == demand
    assert refreshed.frame == frame
    assert refreshed.visual_status is VisualStatus.FRAME


def test_decode_source_refresh_resubmits_the_value_identical_demand() -> None:
    harness = _linked_harness()
    coordinator = _play_linked_audio_run(harness)
    _advance_playing_clock(harness, 480)
    demand = coordinator.state.video_request
    frame = coordinator.state.frame
    assert demand is not None and frame is not None
    issued = len(harness.video_decoder.requests)
    skipped = coordinator.state.skipped_video_demands

    # A decode-source change does not change the Program demand, so waiting for
    # a *different* demand would never re-resolve it: the same demand must be
    # handed to the decoder port again.
    refreshed = coordinator.refresh_decode_source()

    assert len(harness.video_decoder.requests) == issued + 1
    assert harness.video_decoder.requests[-1] == demand
    assert coordinator._video_request_pending == demand
    # Re-submitting one demand is not the decimation counter: no Program instant
    # was skipped by a newer one.
    assert refreshed.skipped_video_demands == skipped
    # The new submission really answers this demand.
    accepted = coordinator.accept_video_frame(
        harness.video_decoder.complete_next()
    )
    assert accepted.visual_status is VisualStatus.FRAME
    assert accepted.frame is not None
    assert accepted.frame.presentation_time == demand.timeline_time
    assert coordinator._video_request_pending is None


def test_refresh_resubmits_a_paused_seek_demand_that_is_still_pending() -> None:
    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.seek(Time.seconds(1))
    pending = coordinator._video_request_pending
    assert pending is not None
    issued = len(harness.video_decoder.requests)

    # The reported case: a paused seek waits for the original media, and the
    # verified proxy becomes usable while that demand is still in flight. The
    # pending demand must be re-submitted instead of waiting for a Program value
    # that can never change.
    coordinator.refresh_decode_source()

    assert len(harness.video_decoder.requests) == issued + 1
    assert harness.video_decoder.requests[-1] == pending
    assert coordinator._video_request_pending == pending
    accepted = coordinator.accept_video_frame(
        harness.video_decoder.complete_next()
    )
    assert accepted.visual_status is VisualStatus.FRAME
    assert coordinator._video_request_pending is None


def test_a_refreshed_delivery_replaces_the_same_program_frame() -> None:
    harness = _linked_harness()
    coordinator = _play_linked_audio_run(harness)
    _advance_playing_clock(harness, 480)
    original = coordinator.state.frame
    assert original is not None and original.decode_sources == ()

    # The value-identical re-submission answers the same Program frame from
    # another physical source. The newer delivery must replace the older copy of
    # that same Program time and tier instead of leaving the superseded source
    # on screen forever.
    coordinator.refresh_decode_source()
    pending = coordinator._video_request_pending
    assert pending is not None
    source = PreviewDecodeSource(
        asset_id="test-asset",
        kind=DecodeSourceKind.PROXY,
        media_revision="rev-a",
        decision=DecodeSourceDecision.PROXY,
        decode_source_identity="proxy:binding:revision",
    )
    accepted = coordinator.accept_video_frame(
        AVPreviewFrame(
            generation=pending.generation,
            clip_id=pending.clip_id,
            presentation_time=pending.timeline_time,
            label="proxy source",
            raster_scale=pending.raster_scale,
            decode_sources=(source,),
        )
    )

    assert accepted.visual_status is VisualStatus.FRAME
    assert accepted.frame is not None
    assert accepted.frame.label == "proxy source"
    assert accepted.frame.decode_sources == (source,)


def test_decode_source_refresh_uses_the_refresh_entry_not_a_plain_request() -> None:
    harness = _linked_harness()
    coordinator = _play_linked_audio_run(harness)
    _advance_playing_clock(harness, 480)
    demand = coordinator.state.video_request
    assert demand is not None
    plain = len(harness.video_decoder.requests)

    coordinator.refresh_decode_source()

    # A decoder port de-duplicates a value-identical live demand, so the refresh
    # must not travel the ordinary request lane: the port has one explicit entry
    # for "same demand value, another physical decode source".
    assert harness.video_decoder.refreshed_requests == (demand,)
    assert len(harness.video_decoder.requests) == plain + 1


def test_decode_source_refresh_keeps_the_transport_and_the_audio_epoch() -> None:
    harness = _linked_harness()
    coordinator = _play_linked_audio_run(harness)
    _advance_playing_clock(harness, 480)
    before = coordinator.state
    audio_requests = harness.audio_decoder.requests
    epoch_before = harness.device.current_epoch

    after = coordinator.refresh_decode_source()

    # A decode-source switch is a video-decode fact only: it never rebuilds the
    # audio epoch, moves the playhead or changes transport intent.
    assert after.playback_status is before.playback_status
    assert after.clock_kind is before.clock_kind
    assert after.requested_playing == before.requested_playing
    assert after.position == before.position
    assert after.device_epoch == before.device_epoch
    assert after.video_time == before.video_time
    assert after.frame == before.frame
    assert harness.device.current_epoch == epoch_before
    assert harness.audio_decoder.requests == audio_requests
    assert harness.audio_decoder.cancelled_requests == ()


def test_scrub_release_reissues_the_exact_demand_after_dedupe() -> None:
    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.play()
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.accept_pcm_buffered(
        harness.audio_decoder.complete_next(marker_byte=7)
    )
    _advance_playing_clock(harness, 480)

    # A continuous scrub is a new generation whose demand is approximate; the
    # release must still reach the decoder with an exact demand for the same
    # Program instant.
    coordinator.seek(coordinator.state.position, scrub=True)
    approximate = harness.video_decoder.requests[-1]
    assert approximate.approximate_scrub is True
    coordinator.seek(coordinator.state.position)
    exact = harness.video_decoder.requests[-1]
    assert exact.approximate_scrub is False
    assert exact.timeline_time == approximate.timeline_time
    assert exact.generation != approximate.generation


# --- Frame-ownership ledger -------------------------------------------------
#
# The Preview coordinator is the acceptance owner of a delivered frame, so the
# frame-ownership ledger gets its accept/drop/replace/release facts from here.
# These tests drive the same fake ports the rest of this file uses; the ledger
# is the only application-global participant, and it is always torn down.


@pytest.fixture
def frame_ledger():
    from movix.app import enable_preview_frame_ledger, preview_frame_ledger

    ledger = enable_preview_frame_ledger()
    try:
        yield ledger
    finally:
        preview_frame_ledger().disable()


def _seed_frame_bytes(frame, byte_count: int) -> None:
    """Record the payload the Qt bridge would have copied for this frame."""

    from movix.app import (
        PreviewFrameIdentity,
        PreviewFrameStage,
        preview_frame_ledger,
    )

    preview_frame_ledger().record_copy(
        stage=PreviewFrameStage.NATIVE_DELIVERY,
        identity=PreviewFrameIdentity(
            generation=frame.generation,
            clip_id=frame.clip_id,
            presentation_seconds=frame.presentation_time.to_fraction(),
            raster_scale=frame.raster_scale,
            raster_width=1920,
            raster_height=1080,
            serial=1,
            decode_source_kind="original",
        ),
        byte_count=byte_count,
    )


def _events(ledger) -> list[tuple[str, str]]:
    from movix.app import PreviewFrameLifecycleRecord

    return [
        (record.event.value, record.reason)
        for record in ledger.snapshot(reset=False).records
        if isinstance(record, PreviewFrameLifecycleRecord)
    ]


def _last_lifecycle(ledger, event) -> object:
    from movix.app import PreviewFrameLifecycleRecord

    matches = [
        record
        for record in ledger.snapshot(reset=False).records
        if isinstance(record, PreviewFrameLifecycleRecord)
        and record.event is event
    ]
    assert matches, f"no {event.value} record was written"
    return matches[-1]


def test_an_accepted_frame_records_its_retained_payload(frame_ledger) -> None:
    from movix.app import PreviewFrameEvent, preview_frame_ledger

    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.play()
    frame = harness.video_decoder.complete_next()
    _seed_frame_bytes(frame, 6_220_800)
    coordinator.accept_video_frame(frame)

    accepted = _last_lifecycle(preview_frame_ledger(), PreviewFrameEvent.ACCEPTED)

    assert accepted.identity.generation == frame.generation
    assert accepted.identity.clip_id == frame.clip_id
    assert accepted.retained_frames == 1
    # The payload recorded by the bridge joins this app-side acceptance even
    # though the bridge knew the real raster and the coordinator does not.
    assert accepted.retained_bytes == 6_220_800


def test_a_frame_of_a_cancelled_generation_is_dropped(frame_ledger) -> None:
    from movix.app import PreviewFrameEvent, preview_frame_ledger

    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.play()
    first = harness.video_decoder.complete_next()
    coordinator.accept_video_frame(first)
    stale = harness.video_decoder.frame_for(
        harness.video_decoder.requests[-1],
        presentation_time=first.presentation_time,
    )

    coordinator.seek(Time(1, 1))
    result = coordinator.accept_video_frame(stale)

    dropped = _last_lifecycle(preview_frame_ledger(), PreviewFrameEvent.DROPPED)
    assert dropped.reason == "generation"
    assert dropped.identity.generation == stale.generation
    assert all(frame.generation != stale.generation for frame in coordinator._video_frames)
    assert result.frame is None or result.frame.generation == coordinator.state.generation


def test_an_approximate_frame_cannot_enter_an_exact_demand(frame_ledger) -> None:
    from dataclasses import replace as dataclass_replace

    from movix.app import PreviewFrameEvent, preview_frame_ledger

    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.play()
    frame = dataclass_replace(harness.video_decoder.complete_next(), exact=False)

    coordinator.accept_video_frame(frame)

    dropped = _last_lifecycle(preview_frame_ledger(), PreviewFrameEvent.DROPPED)
    assert dropped.reason == "approximate_demand"
    assert coordinator._video_frames == []


def test_a_new_generation_releases_the_previous_frames(frame_ledger) -> None:
    from movix.app import PreviewFrameEvent, preview_frame_ledger

    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.play()
    frame = harness.video_decoder.complete_next()
    _seed_frame_bytes(frame, 6_220_800)
    coordinator.accept_video_frame(frame)
    assert coordinator._video_frames

    coordinator.seek(Time(2, 1))

    released = _last_lifecycle(preview_frame_ledger(), PreviewFrameEvent.RELEASED)
    assert released.reason == "cancelled_generation"
    assert released.retained_frames == 1
    assert released.retained_bytes == 6_220_800
    assert coordinator._video_frames == []


def test_closing_releases_every_buffered_frame(frame_ledger) -> None:
    from movix.app import PreviewFrameEvent, preview_frame_ledger

    scenario = make_composite_scenario(source_rate=None)
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-video-unlinked",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    harness = _harness(scenario.project, scenario.timeline.id)
    coordinator = harness.coordinator
    coordinator.play()
    frame = harness.video_decoder.complete_next()
    _seed_frame_bytes(frame, 6_220_800)
    coordinator.accept_video_frame(frame)

    state = coordinator.close()

    assert state.playback_status is PlaybackStatus.CLOSED
    released = _last_lifecycle(preview_frame_ledger(), PreviewFrameEvent.RELEASED)
    assert released.reason == "close"
    assert released.retained_frames == 1
    assert released.retained_bytes == 6_220_800
    assert coordinator._video_frames == []
    assert state.frame is None


def test_a_newer_delivery_replaces_the_same_time_and_tier(frame_ledger) -> None:
    from dataclasses import replace as dataclass_replace

    from movix.app import PreviewFrameEvent, preview_frame_ledger

    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.play()
    first = harness.video_decoder.complete_next()
    coordinator.accept_video_frame(first)
    newer = dataclass_replace(first, label="newer delivery of the same frame")

    coordinator.accept_video_frame(newer)

    events = _events(preview_frame_ledger())
    assert ("replaced", "same_time_tier") in events
    assert coordinator.state.frame == newer


def test_a_frame_behind_the_hard_sync_budget_is_dropped(frame_ledger) -> None:
    from movix.app import PreviewFrameEvent, preview_frame_ledger

    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.seek(Time(3, 1))
    request = harness.video_decoder.requests[-1]
    late = harness.video_decoder.frame_for(
        request,
        presentation_time=Time.zero(),
    )

    coordinator.accept_video_frame(late)

    dropped = _last_lifecycle(preview_frame_ledger(), PreviewFrameEvent.DROPPED)
    assert dropped.reason == "beyond_hard_sync"
    assert dropped.identity.presentation_seconds == Fraction(0)
    assert coordinator._video_frames == []


def test_repeated_seeks_keep_the_frame_buffer_bounded(frame_ledger) -> None:
    from movix.app import (
        PreviewFrameEvent,
        PreviewFrameLifecycleRecord,
        preview_frame_ledger,
    )

    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.play()
    for index in range(12):
        coordinator.seek(Time(index, 4))
        frame = harness.video_decoder.complete_next()
        _seed_frame_bytes(frame, 1_555_200)
        coordinator.accept_video_frame(frame)
        assert (
            len(coordinator._video_frames)
            <= AVPreviewCoordinator._MAX_BUFFERED_VIDEO_FRAMES
        )

    snapshot = preview_frame_ledger().snapshot(reset=False)
    accepted = [
        record
        for record in snapshot.records
        if isinstance(record, PreviewFrameLifecycleRecord)
        and record.event is PreviewFrameEvent.ACCEPTED
    ]
    assert accepted
    assert max(record.retained_bytes for record in accepted) <= (
        AVPreviewCoordinator._MAX_BUFFERED_VIDEO_FRAMES * 1_555_200
    )
