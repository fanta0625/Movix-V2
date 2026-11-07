"""Coordinator-level coverage of the session-only preview raster quality.

Every case drives the real ``AVPreviewCoordinator`` through its existing ports
(the deterministic playback clock and the fake video decoder) and asserts the
demand identity, the accepted picture and the adaptive tier.  No Qt object, no
wall clock and no Project write takes part.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app import (
    AVPreviewCoordinator,
    AutoPreviewQualityTuning,
    FakePlaybackClock,
    FakeVideoDecoder,
    PlaybackStatus,
    PreviewQualityChoice,
    VisualStatus,
)
from movix.core import (
    AudioStream,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._project_snapshot import create_project_semantic_snapshot
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)

from tests.core.support import _CompositeScenarioEditor


_PREVIEW_QUALITY_TUNING = AutoPreviewQualityTuning(
    sample_window=8,
    over_budget_samples=6,
)


def _coordinator(
    *,
    width: int = 1_920,
    height: int = 1_080,
    tuning: AutoPreviewQualityTuning = _PREVIEW_QUALITY_TUNING,
) -> tuple[AVPreviewCoordinator, FakePlaybackClock, FakeVideoDecoder]:
    project = Project.create(
        name="Preview quality project",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(width, height, Fraction(1, 1)),
        ),
        project_id="project-quality",
        sequence_id="sequence-quality",
        timeline_id="timeline-quality",
    )
    asset = project.add_asset(
        asset_id="asset-quality",
        name="Camera Q",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/camera-q.mp4",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                frame_rate=None,
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                sample_rate=48_000,
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    editor = _CompositeScenarioEditor(project)
    video_track = editor.add_track(
        track_id="track-v1", name="V1", kind=TrackKind.MEDIA
    )
    editor.insert_media_clip(
        track_id=video_track.id,
        clip_id="clip-video",
        asset_id=asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
    )
    clock = FakePlaybackClock()
    decoder = FakeVideoDecoder()
    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "session-preview-quality",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    coordinator = AVPreviewCoordinator(
        program=program,
        clock=clock,
        video_decoder=decoder,
        source_revisions={
            dependency.source.asset_id: 1
            for dependency in program.source_dependencies
        },
        quality_tuning=tuning,
    )
    return coordinator, clock, decoder


def test_default_quality_is_automatic_full_raster() -> None:
    coordinator, _clock, decoder = _coordinator()

    state = coordinator.state
    assert state.preview_quality is PreviewQualityChoice.AUTO
    assert state.preview_raster_scale == Fraction(1)
    request = state.video_request
    assert request is not None
    assert request.raster_scale == Fraction(1)
    frame = decoder.complete_next()
    accepted = coordinator.accept_video_frame(frame)
    assert accepted.visual_status is VisualStatus.FRAME
    assert accepted.frame is not None
    assert accepted.frame.raster_scale == Fraction(1)
    # The canonical Program canvas is untouched by the tier projection.
    assert request.canvas == coordinator.state.video_request.canvas


@pytest.mark.parametrize(
    ("choice", "scale"),
    (
        (PreviewQualityChoice.FULL, Fraction(1)),
        (PreviewQualityChoice.HALF, Fraction(1, 2)),
        (PreviewQualityChoice.QUARTER, Fraction(1, 4)),
    ),
)
def test_manual_choice_is_stable_and_carried_by_the_demand(
    choice: PreviewQualityChoice,
    scale: Fraction,
) -> None:
    coordinator, _clock, decoder = _coordinator()

    selected = coordinator.set_preview_quality(choice)
    assert selected.preview_quality is choice
    assert selected.preview_raster_scale == scale
    assert selected.video_request is not None
    assert selected.video_request.raster_scale == scale

    frame = decoder.complete_next()
    accepted = coordinator.accept_video_frame(frame)
    assert accepted.frame is not None and accepted.frame.raster_scale == scale
    # A manual tier is never overridden: repeated scheduler wakeups and seeks
    # keep the exact same tier and the exact same demand identity.
    for _ in range(20):
        accepted = coordinator.pump()
    assert accepted.preview_quality is choice
    assert accepted.preview_raster_scale == scale
    seeked = coordinator.seek(Time(1, 5))
    assert seeked.preview_quality is choice
    assert seeked.video_request is not None
    assert seeked.video_request.raster_scale == scale
    assert seeked.video_request.timeline_time == Time(1, 5)


def test_tier_change_reissues_the_demand_and_keeps_the_accepted_picture() -> None:
    coordinator, _clock, decoder = _coordinator()

    accepted = coordinator.accept_video_frame(decoder.complete_next())
    displayed = accepted.frame
    assert displayed is not None

    changed = coordinator.set_preview_quality(PreviewQualityChoice.HALF)
    assert changed.preview_raster_scale == Fraction(1, 2)
    assert changed.video_request is not None
    assert changed.video_request.raster_scale == Fraction(1, 2)
    assert changed.video_request.timeline_time == displayed.presentation_time
    # No black flash: the accepted picture stays on screen while the current
    # tier is produced.
    assert changed.frame == displayed
    assert changed.visual_status is VisualStatus.FRAME


def test_a_late_frame_of_the_previous_tier_never_replaces_the_clear_frame() -> None:
    coordinator, _clock, decoder = _coordinator()

    # Start at the quarter tier and produce one accepted picture there.
    coordinator.set_preview_quality(PreviewQualityChoice.QUARTER)
    old_request = coordinator.state.video_request
    assert old_request is not None
    quarter = decoder.frame_for(
        old_request,
        presentation_time=old_request.timeline_time,
    )
    accepted = coordinator.accept_video_frame(quarter)
    assert accepted.preview_raster_scale == Fraction(1, 4)

    # Upgrade to the full tier and accept the clear frame of the same time.
    clear_state = coordinator.set_preview_quality(PreviewQualityChoice.FULL)
    clear_request = clear_state.video_request
    assert clear_request is not None
    clear = decoder.frame_for(
        clear_request,
        presentation_time=clear_request.timeline_time,
    )
    accepted = coordinator.accept_video_frame(clear)
    assert accepted.frame == clear

    # The old tier's late delivery of the very same Program time must not take
    # the picture back to the low resolution.
    accepted = coordinator.accept_video_frame(quarter)
    assert accepted.frame == clear
    assert accepted.visual_status is VisualStatus.FRAME


def test_a_frame_of_another_tier_does_not_satisfy_the_pending_demand() -> None:
    coordinator, _clock, decoder = _coordinator()

    coordinator.set_preview_quality(PreviewQualityChoice.HALF)
    request = coordinator.state.video_request
    assert request is not None
    foreign = decoder.frame_for(
        request,
        presentation_time=request.timeline_time,
    )
    from movix.app import AVPreviewFrame

    foreign = AVPreviewFrame(
        generation=foreign.generation,
        clip_id=foreign.clip_id,
        presentation_time=foreign.presentation_time,
        label=foreign.label,
        raster_scale=Fraction(1),
    )
    coordinator.accept_video_frame(foreign)
    assert coordinator._video_request_pending == request


def test_sustained_overspend_downgrades_during_playback() -> None:
    coordinator, clock, decoder = _coordinator()
    tuning = coordinator.quality_tuning
    budget = coordinator.edit_rate.frame_duration

    playing = coordinator.play()
    assert playing.playback_status is PlaybackStatus.BUFFERING
    accepted = coordinator.accept_video_frame(decoder.complete_next())
    assert accepted.playback_status is PlaybackStatus.PLAYING
    assert accepted.preview_raster_scale == Fraction(1)

    # Every formal request costs far more than one frame interval: the demand is
    # issued, the clock advances by the real processing time, and only then is
    # the frame accepted. Both the measured request cost and the resulting
    # backlog say the same thing, exactly as a real over-budget decoder does.
    over_budget = Time(1, 10)
    for _ in range(tuning.sample_window):
        clock.advance(over_budget)
        coordinator.pump()
        clock.advance(over_budget)
        coordinator.accept_video_frame(decoder.complete_next())
    state = coordinator.pump()

    assert state.preview_quality is PreviewQualityChoice.AUTO
    # Sustained over-budget processing moved the tier down (a longer run may
    # take a second step once the cooldown has elapsed), and the current demand
    # carries exactly the resolved tier.
    assert state.preview_raster_scale < Fraction(1)
    assert state.video_request is not None
    assert state.video_request.raster_scale == state.preview_raster_scale
    assert budget == Time(1, 25)


def test_a_single_expensive_request_never_changes_the_tier() -> None:
    coordinator, clock, decoder = _coordinator()

    coordinator.play()
    coordinator.accept_video_frame(decoder.complete_next())
    clock.advance(Time(1, 25))
    coordinator.pump()
    clock.advance(Time(1, 2))
    accepted = coordinator.accept_video_frame(decoder.complete_next())
    state = coordinator.pump()
    assert state.preview_raster_scale == Fraction(1)
    assert accepted.visual_status is VisualStatus.FRAME


def test_pause_settles_back_and_reissues_the_ceiling_demand() -> None:
    coordinator, clock, decoder = _coordinator()
    tuning = coordinator.quality_tuning

    # A half-size monitor ceiling gives the automatic mode room to move.
    coordinator.set_monitor_display_pixels(960, 540)
    assert coordinator.preview_raster_scale == Fraction(1, 2)
    coordinator.play()
    coordinator.accept_video_frame(decoder.complete_next())
    for _ in range(tuning.sample_window):
        clock.advance(Time(1, 10))
        coordinator.pump()
        clock.advance(Time(1, 10))
        coordinator.accept_video_frame(decoder.complete_next())
    degraded = coordinator.pump()
    assert degraded.preview_raster_scale == Fraction(1, 4)

    paused = coordinator.pause()
    assert paused.requested_playing is False
    assert coordinator.quality_settle_pending is True
    # Inside the settle window the interaction is still considered ongoing.
    assert coordinator.pump().preview_raster_scale == Fraction(1, 4)
    clock.advance(tuning.settle)
    settled = coordinator.pump()
    assert settled.preview_raster_scale == Fraction(1, 2)
    assert coordinator.quality_settle_pending is False
    assert settled.video_request is not None
    assert settled.video_request.raster_scale == Fraction(1, 2)
    # The restored clear demand is a real, current demand at the same time.
    assert settled.video_request.timeline_time == settled.video_time


def test_monitor_pixels_derive_the_automatic_ceiling() -> None:
    coordinator, _clock, _decoder = _coordinator(width=3_840, height=2_088)

    full = coordinator.set_monitor_display_pixels(3_840, 2_088)
    assert full.preview_raster_scale == Fraction(1)
    half = coordinator.set_monitor_display_pixels(1_920, 1_044)
    assert half.preview_raster_scale == Fraction(1, 2)
    quarter = coordinator.set_monitor_display_pixels(960, 522)
    assert quarter.preview_raster_scale == Fraction(1, 4)
    # An unknown display reports the canonical raster again.
    unknown = coordinator.set_monitor_display_pixels(0, 0)
    assert unknown.preview_raster_scale == Fraction(1)


def test_manual_choice_ignores_the_monitor_ceiling_and_the_policy() -> None:
    coordinator, _clock, _decoder = _coordinator(width=3_840, height=2_088)

    coordinator.set_monitor_display_pixels(960, 522)
    assert coordinator.preview_raster_scale == Fraction(1, 4)
    manual = coordinator.set_preview_quality(PreviewQualityChoice.FULL)
    assert manual.preview_raster_scale == Fraction(1)
    assert coordinator.quality_settle_pending is False
    # Changing the monitor cannot move a manual tier either.
    assert (
        coordinator.set_monitor_display_pixels(960, 522).preview_raster_scale
        == Fraction(1)
    )


def test_quality_resources_stay_explicitly_bounded_across_tier_changes() -> None:
    coordinator, _clock, decoder = _coordinator()

    for index in range(40):
        coordinator.set_preview_quality(
            (
                PreviewQualityChoice.HALF,
                PreviewQualityChoice.QUARTER,
                PreviewQualityChoice.FULL,
            )[index % 3]
        )
        coordinator.seek(Time(index, 25))
        if coordinator.state.video_request is not None:
            coordinator.accept_video_frame(decoder.complete_next())
        # Every runtime collection the quality path touches stays bounded.
        assert (
            len(coordinator._issued_requests)
            <= coordinator._MAX_TRACKED_REQUESTS
        )
        assert (
            len(coordinator._video_frames)
            <= coordinator._MAX_BUFFERED_VIDEO_FRAMES
        )
    expected = (
        PreviewQualityChoice.HALF,
        PreviewQualityChoice.QUARTER,
        PreviewQualityChoice.FULL,
    )[39 % 3]
    assert coordinator.state.preview_quality is expected


def test_quality_inputs_are_validated() -> None:
    coordinator, _clock, _decoder = _coordinator()
    with pytest.raises(TypeError):
        coordinator.set_preview_quality("half")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        coordinator.set_monitor_display_pixels(-1, 10)
    with pytest.raises(ValueError):
        coordinator.set_monitor_display_pixels(1.5, 10)  # type: ignore[arg-type]


def test_paused_seeking_keeps_the_pump_pending_for_the_settle_window() -> None:
    """A paused automatic Preview still needs one scheduler wakeup source.

    The tier starts at the monitor ceiling, so nothing has to be restored yet.
    Paused seeking is nevertheless an interaction: without a wakeup the policy
    could neither observe sustained over-budget requests nor complete its own
    settle window. The same property covers both, and a manual tier never asks
    for the pump at all.
    """

    coordinator, clock, _decoder = _coordinator()
    tuning = coordinator.quality_tuning

    assert coordinator.quality_settle_pending is False
    assert coordinator.quality_pump_pending is False

    coordinator.seek(Time(1, 5))
    assert coordinator.quality_pump_pending is True
    assert (
        coordinator.preview_raster_scale == coordinator._auto_quality.base_scale
    )

    # The wakeup is bounded by the documented settle window, not by an idle
    # timer that would keep running forever.
    clock.advance(tuning.settle)
    settled = coordinator.pump()
    assert settled.preview_raster_scale == coordinator._auto_quality.base_scale
    assert coordinator.quality_pump_pending is False

    # A manual tier keeps the same pump state independent of the interaction.
    coordinator.set_preview_quality(PreviewQualityChoice.HALF)
    coordinator.seek(Time(2, 5))
    assert coordinator.quality_pump_pending is False
    clock.advance(tuning.settle)
    assert coordinator.pump().preview_raster_scale == Fraction(1, 2)
