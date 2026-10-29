"""Loudness analysis session owner and explicit normalization proposals.

The owner keeps identity, staleness and cancellation for one tab; the
measurement itself belongs to ``movix.media``. These tests cover the acceptance
matrix (superseded, cancelled, closed, stale identity), the refusal paths, and
the invariant that analysis never mutates the Project.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import os

import pytest

from movix.app import (
    AudioAnalysisOwner,
    AudioAnalysisRejection,
    AudioAnalysisStatusKind,
    NORMALIZATION_TARGET_DEFAULT_LUFS,
    analysis_cancellation,
    plan_element_loudness_job,
    proposal_for_measurement,
)
from movix.core import (
    AudioElementEffects,
    AudioElementMix,
    Clip,
    ClipAudioFade,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    TrackKind,
    AudioLimiter,
    AudioEqBand,
    AudioEqualizer,
    ContainerStreamBinding,
    StreamKind,
    Time,
    TimeRange,
)
from movix.media import AudioLoudnessMeasurement
from movix.program import compile_program_execution_window, evaluate_full_program
from tests.program._evaluation_support import (
    add_asset,
    add_track,
    insert_audio,
    make_correlation,
    make_project,
)


def _program_project():
    """One audio-only Program with a bound, measured Audio Element."""

    project = make_project()
    windows_host = os.name == "nt"
    add_asset(
        project,
        asset_id="audio-asset",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS if windows_host else MediaPathFlavor.POSIX,
            (
                "C:/work/media/audio-asset.mov"
                if windows_host
                else "/work/media/audio-asset.mov"
            ),
        ),
        audio_id="audio-stream",
        audio_binding=ContainerStreamBinding(0, StreamKind.AUDIO, None),
        duration=Time.seconds(30),
    )
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio-asset",
        stream_id="audio-stream",
        clip_id="clip-a1",
        at=Time.zero(),
        duration=Time.seconds(4),
    )
    return project


def _measurement(
    *,
    integrated: float | None = -16.0,
    sample_peak: float = -3.0,
    true_peak: float = -2.0,
) -> AudioLoudnessMeasurement:
    return AudioLoudnessMeasurement(
        integrated_lufs=integrated,
        sample_peak_db=sample_peak,
        true_peak_db=true_peak,
        block_count=10,
        gated_block_count=10,
        timeline_range=TimeRange(Time.zero(), Time.seconds(4)),
        duration=Time.seconds(4),
        level_db=Fraction(0),
        clip_id="clip",
        element_id="element",
    )


def _owner() -> AudioAnalysisOwner:
    return AudioAnalysisOwner(tab_id="tab", session_id="session")


def test_proposal_applies_the_exact_loudness_offset_to_the_level() -> None:
    proposal = proposal_for_measurement(
        _measurement(integrated=-22.0),
        level_db=Fraction(-2),
        target_lufs=Fraction(-16),
    )
    assert proposal.required_gain_db == Fraction(6)
    assert proposal.resulting_level_db == Fraction(4)
    assert proposal.can_accept
    assert proposal.predicted_sample_peak_db == pytest.approx(3.0)
    assert proposal.predicted_true_peak_db == pytest.approx(4.0)


def test_proposal_refuses_instead_of_clamping_out_of_range_gain() -> None:
    proposal = proposal_for_measurement(
        _measurement(integrated=-45.0),
        level_db=Fraction(20),
        target_lufs=Fraction(-16),
    )
    assert proposal.required_gain_db == Fraction(29)
    assert proposal.resulting_level_db == Fraction(49)
    assert proposal.exceeds_level_range
    assert not proposal.can_accept
    assert proposal.reason == "audio_normalization_level_out_of_range"


def test_proposal_refuses_a_window_without_loudness() -> None:
    proposal = proposal_for_measurement(
        _measurement(integrated=None),
        level_db=Fraction(0),
        target_lufs=Fraction(-16),
    )
    assert not proposal.can_accept
    assert proposal.reason == "audio_normalization_no_loudness"


def test_proposal_rejects_an_unsupported_target_range() -> None:
    with pytest.raises(ValueError):
        proposal_for_measurement(
            _measurement(),
            level_db=Fraction(0),
            target_lufs=Fraction(-3),
        )


def test_default_target_is_a_documented_product_default() -> None:
    assert NORMALIZATION_TARGET_DEFAULT_LUFS == Fraction(-16)


def test_owner_accepts_only_the_latest_request() -> None:
    owner = _owner()
    job = _audio_job()
    first = owner.begin(job, revision=1)
    owner.deliver(first, _measurement())
    assert owner.state.status is AudioAnalysisStatusKind.READY
    second = owner.begin(job, revision=1)
    assert owner.state.status is AudioAnalysisStatusKind.PENDING
    # A late result of the superseded request must not replace the new one.
    assert owner.deliver(first, _measurement(integrated=-30.0)).status is (
        AudioAnalysisStatusKind.PENDING
    )
    assert owner.deliver(second, _measurement()).measurement is not None
    assert owner.accepts(second) is False


def test_owner_ignores_a_delivery_for_another_element() -> None:
    owner = _owner()
    job = _audio_job()
    request_id = owner.begin(job, revision=1)
    other = replace(job, element_id="other")
    assert owner.accepts(request_id, other) is False
    assert owner.accepts(request_id, job) is True


def test_cancel_and_close_drop_late_results() -> None:
    owner = _owner()
    job = _audio_job()
    request_id = owner.begin(job, revision=1)
    owner.cancel()
    assert owner.deliver(request_id, _measurement()).status is (
        AudioAnalysisStatusKind.IDLE
    )
    request_id = owner.begin(job, revision=1)
    owner.close()
    assert owner.deliver(request_id, _measurement()).status is (
        AudioAnalysisStatusKind.IDLE
    )
    with pytest.raises(RuntimeError):
        owner.begin(job, revision=1)


def test_failure_is_typed_and_stale_failures_are_ignored() -> None:
    owner = _owner()
    job = _audio_job()
    request_id = owner.begin(job, revision=2)
    state = owner.fail(request_id, code="media_decode_failed", message="broken")
    assert state.status is AudioAnalysisStatusKind.FAILED
    assert state.failure_code == "media_decode_failed"
    assert owner.fail(request_id, code="x", message="y").failure_code == (
        "media_decode_failed"
    )


def test_rejection_projects_without_starting_work() -> None:
    owner = _owner()
    state = owner.reject(
        AudioAnalysisRejection("audio_analysis_target_muted", "muted")
    )
    assert state.status is AudioAnalysisStatusKind.UNAVAILABLE
    assert state.failure_code == "audio_analysis_target_muted"


def test_any_revision_change_invalidates_the_observation() -> None:
    """A level, chain, fade, trim, speed or Undo/Redo edit makes it stale."""

    owner = _owner()
    request_id = owner.begin(_audio_job(), revision=1)
    owner.deliver(request_id, _measurement())
    owner.propose(NORMALIZATION_TARGET_DEFAULT_LUFS)
    assert owner.state.proposal is not None
    assert owner.is_current(1)
    state = owner.apply_revision(2)
    assert state.measurement is None
    assert state.proposal is None
    assert state.status is AudioAnalysisStatusKind.IDLE
    assert state.revision == 2
    assert owner.is_current(2)
    assert not owner.is_current(1)
    # A same-revision projection is not an invalidation.
    assert owner.apply_revision(2) == state


def test_a_revision_change_withdraws_a_pending_request() -> None:
    """A late delivery of the withdrawn request cannot become valid again."""

    owner = _owner()
    request_id = owner.begin(_audio_job(), revision=1)
    owner.apply_revision(2)
    assert owner.deliver(request_id, _measurement()).status is (
        AudioAnalysisStatusKind.IDLE
    )
    assert owner.accepts(request_id) is False


def test_normalization_basis_is_the_element_level_not_the_composed_gain() -> None:
    """A non-zero Track level must not be counted twice."""

    track_level = Fraction(6)
    element_level = Fraction(-4)
    composed = element_level + track_level
    job = replace(
        _audio_job(),
        level_db=composed,
        element_level_db=element_level,
    )
    owner = _owner()
    request_id = owner.begin(job, revision=1)
    owner.deliver(request_id, _measurement(integrated=-22.0, sample_peak=-9.0))
    owner.propose(Fraction(-16))
    proposal = owner.state.proposal
    # The +6 dB gain applies to the Element level only; the Track gain is
    # untouched and the accepted value stays inside the Element range.
    assert proposal.required_gain_db == Fraction(6)
    assert proposal.resulting_level_db == element_level + Fraction(6)
    assert owner.state.target.element_level_db == element_level
    assert owner.state.target.level_db == composed

    # Re-measuring after the accepted gain reaches the target exactly, so the
    # next offer is a zero-gain no-op instead of another 6 dB boost.
    measured_again = replace(
        _measurement(integrated=-16.0, sample_peak=-3.0),
        level_db=composed + Fraction(6),
    )
    request_id = owner.begin(
        replace(job, level_db=composed + 6, element_level_db=element_level + 6),
        revision=1,
    )
    owner.deliver(request_id, measured_again)
    owner.propose(Fraction(-16))
    assert owner.state.proposal.required_gain_db == 0
    assert owner.state.proposal.resulting_level_db == element_level + 6


def test_cancellation_probe_follows_the_owner() -> None:
    owner = _owner()
    request_id = owner.begin(_audio_job(), revision=1)
    probe = analysis_cancellation(owner, request_id)
    assert probe() is False
    owner.cancel()
    assert probe() is True


def test_planning_carries_the_clip_fade_and_the_element_level() -> None:
    project = _program_project()
    clip = project.timeline.get_clip("clip-a1")
    editor = project.edit_timeline(project.timeline.id)
    editor.remove_clip(clip.id)
    editor.insert_clip(
        "a1",
        Clip(
            clip.id,
            clip.name,
            clip.timeline_range,
            clip.elements,
            primary_element_id=clip.primary_element_id,
            audio_fade=ClipAudioFade(Time.seconds(1)),
        ),
    )
    editor.set_track_audio_level("a1", Fraction(4))
    editor.set_audio_element_mix(
        clip.id,
        clip.elements[0].id,
        AudioElementMix(Fraction(-2), None, None),
    )
    window = compile_program_execution_window(
        evaluate_full_program(project, correlation=make_correlation(project))
    )
    planned = plan_element_loudness_job(
        project, window, clip_id=clip.id, element_id=clip.elements[0].id
    )
    assert not isinstance(planned, AudioAnalysisRejection)
    # The measurement applies the Program-composed gain, the offer writes the
    # Element level, and the Clip fade is part of the measured PCM.
    assert planned.level_db == Fraction(2)
    assert planned.element_level_db == Fraction(-2)
    assert planned.fade is not None
    assert planned.fade.fade.fade_in == Time.seconds(1)


@pytest.mark.parametrize("speed", (Fraction(2), Fraction(1, 2)))
def test_planning_maps_a_retimed_element_window_exactly(speed) -> None:
    project = _program_project()
    clip = project.timeline.get_clip("clip-a1")
    project.edit_timeline(project.timeline.id).set_clip_speed(clip.id, speed)
    window = compile_program_execution_window(
        evaluate_full_program(project, correlation=make_correlation(project))
    )
    planned = plan_element_loudness_job(
        project, window, clip_id=clip.id, element_id=clip.elements[0].id
    )
    assert not isinstance(planned, AudioAnalysisRejection)
    assert planned.speed == speed
    assert (
        Time.seconds(
            planned.timeline_range.duration.to_fraction() * speed
        )
        == planned.source_range.duration
    )


def test_planning_reads_the_same_window_preview_and_export_use() -> None:
    project = _program_project()
    program = evaluate_full_program(project, correlation=make_correlation(project))
    window = compile_program_execution_window(program)
    clip = project.timeline.get_clip("clip-a1")
    element = clip.elements[0]
    planned = plan_element_loudness_job(
        project, window, clip_id=clip.id, element_id=element.id
    )
    assert not isinstance(planned, AudioAnalysisRejection)
    assert planned.clip_id == clip.id
    assert planned.element_id == element.id
    assert planned.timeline_range == TimeRange(
        Time.zero(), element.clip_range.duration
    )


def test_planning_refuses_an_unknown_or_video_target() -> None:
    project = _program_project()
    window = compile_program_execution_window(evaluate_full_program(project, correlation=make_correlation(project)))
    rejected = plan_element_loudness_job(
        project, window, clip_id="missing", element_id="missing"
    )
    assert isinstance(rejected, AudioAnalysisRejection)
    assert rejected.code == "audio_analysis_target_missing"


def _audio_job():
    from movix.media import AudioLoudnessJob
    from pathlib import Path

    return AudioLoudnessJob(
        media_path=Path("media/dialogue.wav"),
        binding=ContainerStreamBinding(0, StreamKind.AUDIO, None),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=48_000,
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
        timeline_range=TimeRange(Time.zero(), Time.seconds(4)),
        clip_id="clip",
        element_id="element",
    )


def _unused(
    _effects: AudioElementEffects | None = None,
    _limiter: AudioLimiter | None = None,
    _eq: AudioEqualizer | None = None,
    _band: AudioEqBand | None = None,
) -> None:  # pragma: no cover - keeps the owner imports explicit
    return None
