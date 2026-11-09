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
    PreviewDisplayCost,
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


_REAL_CANVAS = (3_840, 2_088)
"""Program canvas of the real material the automatic policy was observed on."""

_PAUSED_TUNING = AutoPreviewQualityTuning(
    sample_window=8, over_budget_samples=6
)


def _report(
    coordinator,
    frame,
    cost: Time,
    *,
    generation: int | None = None,
    clip_id: str | None = None,
    presentation_time: Time | None = None,
    raster_scale: Fraction | None = None,
    canvas_pixels: tuple[int, int] | None = None,
) -> PreviewDisplayCost:
    """Build one monitor measurement for the exact frame it belongs to."""

    return PreviewDisplayCost(
        generation=frame.generation if generation is None else generation,
        clip_id=frame.clip_id if clip_id is None else clip_id,
        presentation_time=(
            frame.presentation_time
            if presentation_time is None
            else presentation_time
        ),
        raster_scale=(
            frame.raster_scale if raster_scale is None else raster_scale
        ),
        canvas_pixels=(
            coordinator._monitor_display_pixels
            if canvas_pixels is None
            else canvas_pixels
        ),
        cost=cost,
    )


def _sample_ms(coordinator) -> list[float]:
    """Return the bounded evidence window in milliseconds, oldest first."""

    return [
        round(float(sample.to_fraction() * 1000), 3)
        for sample in coordinator._auto_quality._samples
    ]


def _playing_frames():
    """Return two accepted frames of one generation at two Program times.

    Both frames share their generation, their raster tier and the monitor
    geometry, which is exactly why the frame identity and nothing weaker must
    decide which request sample a monitor measurement completes.
    """

    coordinator, clock, decoder = _coordinator(
        width=_REAL_CANVAS[0],
        height=_REAL_CANVAS[1],
        tuning=_PAUSED_TUNING,
    )
    coordinator.set_monitor_display_pixels(*_REAL_CANVAS)
    assert coordinator.play().playback_status is PlaybackStatus.BUFFERING
    older = decoder.complete_next()
    coordinator.accept_video_frame(older)
    clock.advance(coordinator.edit_rate.frame_duration)
    coordinator.pump()
    clock.advance(Time(1, 100))  # the newer frame's request cost: 10 ms
    newer = decoder.complete_next()
    coordinator.accept_video_frame(newer)
    assert older.generation == newer.generation
    assert older.raster_scale == newer.raster_scale
    assert older.presentation_time != newer.presentation_time
    return coordinator, clock, decoder, older, newer


def _paused_half_tier() -> tuple[
    AVPreviewCoordinator, FakePlaybackClock, FakeVideoDecoder
]:
    """Return a paused Preview driven one step below its full ceiling.

    Sustained over-budget Program seeks bring the automatic tier down to 1/2
    while the monitor ceiling stays at the canonical full raster, which is the
    only state in which the policy may climb back.  The accepted picture never
    lags the transport here, so the sustained-backlog signal is silent and the
    request cost is the only evidence under test.
    """

    coordinator, clock, decoder = _coordinator(
        width=_REAL_CANVAS[0],
        height=_REAL_CANVAS[1],
        tuning=_PAUSED_TUNING,
    )
    # The monitor reports the canonical raster, so the ceiling is the full
    # raster and the per-frame display cost has the geometry it belongs to.
    coordinator.set_monitor_display_pixels(*_REAL_CANVAS)
    assert coordinator.preview_raster_scale == Fraction(1)
    _drive_paused(
        coordinator,
        clock,
        decoder,
        cost=Time(1, 10),
        samples=_PAUSED_TUNING.sample_window,
    )
    assert coordinator.preview_raster_scale == Fraction(1, 2)
    assert coordinator._auto_quality.base_scale == Fraction(1)
    # Past the documented hold window: only cost evidence may move the tier now.
    clock.advance(_PAUSED_TUNING.upgrade_hold)
    return coordinator, clock, decoder


def _drive_paused(
    coordinator: AVPreviewCoordinator,
    clock: FakePlaybackClock,
    decoder: FakeVideoDecoder,
    *,
    cost: Time,
    samples: int,
    display: Time | None = None,
    geometry: tuple[int, int] | None = None,
) -> None:
    """Deliver ``samples`` paused seeks whose request cost is ``cost``."""

    for index in range(samples):
        coordinator.seek(Time.frames(index, coordinator.edit_rate))
        clock.advance(cost)
        coordinator.accept_video_frame(decoder.complete_next())
        if display is not None:
            frame = coordinator.state.frame
            assert frame is not None
            coordinator.observe_preview_display_cost(
                _report(
                    coordinator,
                    frame,
                    display,
                    canvas_pixels=geometry,
                )
            )
        coordinator.pump()


def test_a_near_budget_delivery_never_authorises_a_larger_raster() -> None:
    """The reported regression, at the coordinator boundary.

    25 fps means a 40 ms budget and a 20 ms headroom share.  Eight deliveries of
    30 ms plus 5 ms of monitor work stay inside the budget (35 ms) but are
    nowhere near headroom, so the automatic tier must stay at 1/2 instead of
    climbing to the full raster.  HEAD decides the opposite: every sample is
    "not over budget", which it accepted as headroom.
    """

    coordinator, clock, decoder = _paused_half_tier()
    _drive_paused(
        coordinator,
        clock,
        decoder,
        cost=Time(3, 100),
        display=Time(1, 200),
        samples=_PAUSED_TUNING.sample_window,
    )
    state = coordinator.pump()
    assert state.preview_quality is PreviewQualityChoice.AUTO
    assert state.preview_raster_scale == Fraction(1, 2)
    assert state.video_request is not None
    assert state.video_request.raster_scale == Fraction(1, 2)


def test_sustained_headroom_still_climbs_toward_the_ceiling() -> None:
    """One step per evidence window, and never before the window is full."""

    coordinator, clock, decoder = _paused_half_tier()
    window = _PAUSED_TUNING.sample_window
    # 8 ms request + 3 ms monitor work is well inside the 20 ms share.
    _drive_paused(
        coordinator,
        clock,
        decoder,
        cost=Time(1, 125),
        display=Time(3, 1_000),
        samples=window - 1,
    )
    assert coordinator.pump().preview_raster_scale == Fraction(1, 2)
    _drive_paused(
        coordinator,
        clock,
        decoder,
        cost=Time(1, 125),
        display=Time(3, 1_000),
        samples=1,
    )
    assert coordinator.pump().preview_raster_scale == Fraction(1)


def test_display_cost_evidence_is_isolated_by_frame_tier_and_geometry() -> None:
    """A report may only speak about the frame, tier and monitor it measured."""

    # A report at the previous monitor size is not evidence for this one.
    coordinator, clock, decoder = _paused_half_tier()
    _drive_paused(
        coordinator,
        clock,
        decoder,
        cost=Time(1, 125),
        display=Time(9, 50),  # 180 ms of monitor work would be enormous
        samples=_PAUSED_TUNING.sample_window,
        geometry=(1_920, 1_044),
    )
    # It was discarded, so the honest request cost alone still climbed.
    assert coordinator.pump().preview_raster_scale == Fraction(1)

    for stale in (
        {"generation": +1},
        {"raster_scale": Fraction(1, 4)},
        {"canvas_pixels": (10, 10)},
        {"canvas_pixels": (1_920, 1_044)},
        {"presentation_time": Time(2, 5)},
        {"clip_id": "clip-somewhere-else"},
    ):
        coordinator, _clock, _decoder = _paused_half_tier()
        frame = coordinator.state.frame
        assert frame is not None
        payload = dict(
            generation=frame.generation,
            clip_id=frame.clip_id,
            presentation_time=frame.presentation_time,
            raster_scale=frame.raster_scale,
            canvas_pixels=coordinator._monitor_display_pixels,
            cost=Time(9, 50),
        )
        for key, value in stale.items():
            payload[key] = (
                coordinator.state.generation + value
                if key == "generation"
                else value
            )
        coordinator.observe_preview_display_cost(PreviewDisplayCost(**payload))
        # The rejected report never entered the evidence window.
        assert len(coordinator._auto_quality._samples) == 0
        assert coordinator._auto_quality._pending_delivery is None


def test_a_late_report_of_an_older_frame_cannot_join_the_newer_sample() -> None:
    """Two frames of one generation share tier and geometry, not identity.

    The reported regression: the newer frame's delivery is still waiting for its
    own monitor measurement when the older frame's measurement arrives. Only the
    complete frame identity can tell them apart, so the late report must be
    dropped instead of turning a 10 ms request into a 210 ms sample.
    """

    coordinator, _clock, _decoder, older, newer = _playing_frames()
    before = _sample_ms(coordinator)
    coordinator.observe_preview_display_cost(
        _report(coordinator, older, Time(1, 5))  # a late 200 ms report
    )
    assert _sample_ms(coordinator) == before
    assert coordinator._auto_quality._pending_delivery is not None
    coordinator.observe_preview_display_cost(
        _report(coordinator, newer, Time(1, 200))  # the newer frame's own 5 ms
    )
    assert _sample_ms(coordinator) == [*before, 15.0]
    assert coordinator._auto_quality._pending_delivery is None


def test_a_repeated_report_cannot_consume_another_frames_sample() -> None:
    """The same frame reported again after its sample was committed is inert."""

    coordinator, _clock, _decoder, older, newer = _playing_frames()
    before = _sample_ms(coordinator)
    report = _report(coordinator, older, Time(1, 5))
    for _ in range(3):
        coordinator.observe_preview_display_cost(report)
    assert _sample_ms(coordinator) == before
    assert coordinator._auto_quality._pending_delivery is not None
    coordinator.observe_preview_display_cost(
        _report(coordinator, newer, Time(1, 200))
    )
    assert _sample_ms(coordinator) == [*before, 15.0]
    # The committed frame's report is repeated: there is no slot left for it.
    for _ in range(2):
        coordinator.observe_preview_display_cost(
            _report(coordinator, newer, Time(1, 200))
        )
    assert _sample_ms(coordinator) == [*before, 15.0]
    assert coordinator._auto_quality._pending_delivery is None


def test_the_newer_frames_report_still_adds_exactly_once() -> None:
    """A rejected report leaves the open delivery exactly as it was."""

    coordinator, _clock, _decoder, older, newer = _playing_frames()
    before = _sample_ms(coordinator)
    assert (
        coordinator._auto_quality.observe_display_cost(
            Time(1, 5),
            frame_key=(
                older.generation,
                older.clip_id,
                older.presentation_time,
                older.raster_scale,
            ),
        )
        is False
    )
    assert coordinator._auto_quality._pending_delivery is not None
    coordinator.observe_preview_display_cost(
        _report(coordinator, newer, Time(1, 200))
    )
    coordinator.observe_preview_display_cost(
        _report(coordinator, newer, Time(1, 200))
    )
    assert _sample_ms(coordinator) == [*before, 15.0]


def test_an_unpaired_delivery_is_still_committed_by_the_next_tick() -> None:
    """A delivery that never gets a monitor report is committed as it is."""

    coordinator, clock, _decoder, _older, _newer = _playing_frames()
    before = _sample_ms(coordinator)
    assert coordinator._auto_quality._pending_delivery is not None
    clock.advance(Time(1, 4))
    coordinator.pump()
    assert _sample_ms(coordinator) == [*before, 10.0]
    assert coordinator._auto_quality._pending_delivery is None


def test_a_generation_change_discards_the_pending_delivery() -> None:
    """A seek cancels the work an open delivery belonged to.

    Generation 1's frame still holds its 10 ms request cost when the user
    seeks. That delivery must end with its generation: its late 200 ms monitor
    report is not evidence about generation 2, and the completed samples are
    kept because they describe the tier and the machine, not the generation
    that ended.
    """

    coordinator, _clock, _decoder, _older, newer = _playing_frames()
    assert coordinator._auto_quality._pending_delivery is not None
    before = _sample_ms(coordinator)
    seeked = coordinator.seek(Time(1, 2))
    assert seeked.generation > newer.generation
    assert coordinator._auto_quality._pending_delivery is None
    coordinator.observe_preview_display_cost(
        _report(coordinator, newer, Time(1, 5))  # the superseded 200 ms report
    )
    assert _sample_ms(coordinator) == before
    assert coordinator._auto_quality._pending_delivery is None


def test_a_superseded_generation_is_not_committed_by_the_next_tick() -> None:
    """The old request cost never reaches the evidence window through a tick."""

    coordinator, clock, _decoder, _older, _newer = _playing_frames()
    before = _sample_ms(coordinator)
    coordinator.seek(Time(1, 2))
    clock.advance(Time(1, 10))
    coordinator.pump()
    assert _sample_ms(coordinator) == before
    assert coordinator._auto_quality._pending_delivery is None


def test_the_current_generation_pairs_its_own_report_after_a_seek() -> None:
    """The generation guard is independent of the slot being empty.

    A current-generation delivery is open when the superseded generation's
    report arrives: it must be rejected without consuming that slot, and the
    current frame's own report must still complete it exactly once.
    """

    coordinator, clock, decoder, _older, newer = _playing_frames()
    initial = _sample_ms(coordinator)
    seeked = coordinator.seek(Time(1, 2))
    assert seeked.generation > newer.generation
    assert _sample_ms(coordinator) == initial
    current = decoder.complete_next()
    assert current.generation == coordinator._generation
    clock.advance(Time(1, 100))  # the current frame's request cost: 10 ms
    coordinator.accept_video_frame(current)
    # Accepting the current generation's frame did not commit the discarded one.
    assert _sample_ms(coordinator) == initial
    assert coordinator._auto_quality._pending_delivery is not None

    coordinator.observe_preview_display_cost(
        _report(coordinator, newer, Time(1, 5))  # superseded generation
    )
    assert _sample_ms(coordinator) == initial
    assert coordinator._auto_quality._pending_delivery is not None

    coordinator.observe_preview_display_cost(
        _report(coordinator, current, Time(1, 200))  # 5 ms of the current frame
    )
    assert _sample_ms(coordinator) == [*initial, 15.0]
    assert coordinator._auto_quality._pending_delivery is None


def test_a_manual_tier_ignores_every_display_cost() -> None:
    coordinator, clock, decoder = _paused_half_tier()
    assert (
        coordinator.set_preview_quality(PreviewQualityChoice.QUARTER)
        .preview_raster_scale
        == Fraction(1, 4)
    )
    _drive_paused(
        coordinator,
        clock,
        decoder,
        cost=Time(1, 125),
        display=Time(3, 1_000),
        samples=_PAUSED_TUNING.sample_window,
    )
    assert coordinator.pump().preview_raster_scale == Fraction(1, 4)


def test_a_display_cost_after_close_is_ignored() -> None:
    coordinator, _clock, _decoder = _paused_half_tier()
    frame = coordinator.state.frame
    assert frame is not None
    report = _report(coordinator, frame, Time(1, 100))
    coordinator.close()
    coordinator.observe_preview_display_cost(report)
    with pytest.raises(TypeError):
        # A wrong value type is a programming error even on a closed owner.
        coordinator.observe_preview_display_cost(
            report.cost  # type: ignore[arg-type]
        )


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
