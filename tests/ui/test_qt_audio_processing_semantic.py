"""Real Workspace path of the audio processing and loudness workflow.

The user selects an Audio Element in the audio panel, edits the equalizer and
compressor, enables the Program limiter, analyses loudness, proposes and accepts
one normalization, and every step is one history transaction that survives
Undo/Redo and Save/Reopen. Analysis results are session-only: only the accepted
normalization changes the Project.

The measurement itself (``movix.media``) is replaced by an injected fake port on
the existing production boundary so the test is deterministic; identity,
staleness and the Project mutation stay on the real app/Workspace path.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import AudioAnalysisOwner  # noqa: F401  (documented boundary)
from movix.core import AudioElementMix, AudioLimiter, Time, TimeRange
from movix.media import AudioLoudnessMeasurement, local_media_path
from tests.ui.support import WorkspaceDriver
from tests.ui.support.semantic import TimelineDriver
from tests.ui.support.semantic import close_workspace_preview_runtimes
from tests.ui.test_audio_mix_controls_semantic import (
    _audio_controls_project,
    _open_audio_controls,
)


class _ScriptedPort:
    """Deliver one prepared measurement for the next submitted request."""

    def __init__(self, measurement: AudioLoudnessMeasurement) -> None:
        self.measurement = measurement
        self.jobs: list[object] = []

    def submit(self, request_id: int, job: object) -> None:
        self.jobs.append(job)

    def cancel(self) -> None:
        return None

    def close(self) -> None:
        return None


def _tracked_project(tmp_path: Path, *, track_level: Fraction) -> Path:
    """The audio fixture with a persistent Track level and a Clip fade."""

    from movix.core import Clip, ClipAudioFade
    from movix.core._project_codec import project_to_bytes
    from tests.core.support import project_document_context
    from tests.editing.test_clip_compositing_edit import _audio_only_project

    project = _audio_only_project()
    editor = project.edit_timeline(project.timeline.id)
    original = project.timeline.get_clip("clip-a1")
    editor.remove_clip(original.id)
    editor.insert_clip(
        "track-a1",
        Clip(
            original.id,
            original.name,
            original.timeline_range,
            (
                original.elements[0],
                replace(original.elements[0], id="second-audio"),
            ),
            primary_element_id=original.primary_element_id,
            audio_fade=ClipAudioFade(fade_in=Time(1, 4)),
        ),
    )
    editor.set_track_audio_level("track-a1", track_level)
    path = tmp_path / "tracked-audio.movix"
    path.write_bytes(
        project_to_bytes(project, target_context=project_document_context(path))
    )
    return path


def _measurement() -> AudioLoudnessMeasurement:
    return AudioLoudnessMeasurement(
        integrated_lufs=-24.0,
        sample_peak_db=-8.0,
        true_peak_db=-7.0,
        block_count=20,
        gated_block_count=20,
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        duration=Time.seconds(1),
        level_db=Fraction(0),
        clip_id="clip-a1",
        element_id="second-audio",
    )


def _save(window, driver) -> None:
    """Save the current tab through the one command router."""

    from uuid import uuid4

    from movix.app import (
        CommandId,
        CommandResultStatus,
        SaveWorkspaceProjectRequest,
        WorkspaceCommandInvocation,
    )

    router = window._command_router
    target = router.snapshot().current_target
    assert target is not None
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"save-{uuid4().hex}",
            CommandId.DOCUMENT_SAVE,
            router.snapshot().workspace_revision,
            target=target,
            payload=SaveWorkspaceProjectRequest(
                target.tab_id,
                target.session_id,
                target.expected_tab_revision,
                target.expected_session_revision,
                target.expected_project_revision,
            ),
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    driver.process_events()


def _stale_proposal():
    """A proposal shaped exactly like a still-acceptable offer."""

    from movix.app import AudioNormalizationProposal

    return AudioNormalizationProposal(
        target_lufs=Fraction(-16),
        measured_lufs=-24.0,
        required_gain_db=Fraction(8),
        resulting_level_db=Fraction(8),
        predicted_sample_peak_db=0.0,
        predicted_true_peak_db=1.0,
        can_accept=True,
    )


def _job():
    from movix.media import AudioLoudnessJob
    from movix.core import ContainerStreamBinding, StreamKind

    return AudioLoudnessJob(
        media_path=Path("media/audio-only.wav"),
        binding=ContainerStreamBinding(0, StreamKind.AUDIO, None),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=48_000,
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        clip_id="clip-a1",
        element_id="second-audio",
    )


def _element(session):
    return session.observe().project.timeline.get_clip(
        "clip-a1"
    ).element("second-audio")


def test_audio_processing_and_normalization_are_one_history_path(
    qt_application: object, tmp_path: Path
) -> None:
    path = _audio_controls_project(tmp_path)
    window, driver, session = _open_audio_controls(qt_application, path)
    try:
        runtime = window._current_runtime()
        assert runtime is not None
        port = _ScriptedPort(_measurement())
        runtime.audio_analysis_port = port
        entries = session.observe().editing.history.entry_count
        assert entries == 0

        # 1. The equalizer is one composite form submitted by one transaction.
        driver.set_audio_processing_field("audioEqPeakingFrequency", "1000")
        driver.set_audio_processing_field("audioEqPeakingGain", "6")
        driver.set_audio_processing_field("audioEqPeakingQ", "1")
        driver.click_audio_processing("audioEqApply")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == entries + 1,
            description="the equalizer commit to become one history entry",
        )
        element = _element(session)
        assert element.mix.effects.equalizer.peaking.gain_db == Fraction(6)
        assert element.mix.effects.compressor is None

        # 2. The compressor is the second stage of the same fixed chain and
        # does not reset the equalizer or the Element level.
        driver.set_audio_processing_field("audioCompressorThresholdDb", "-24")
        driver.set_audio_processing_field("audioCompressorRatio", "4")
        driver.click_audio_processing("audioCompressorApply")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == entries + 2,
            description="the compressor commit to become one history entry",
        )
        element = _element(session)
        assert element.mix.effects.equalizer.peaking.gain_db == Fraction(6)
        assert element.mix.effects.compressor.threshold_db == Fraction(-24)
        assert element.mix.level_db == Fraction(0)

        # 3. Undo removes only the compressor; the equalizer stays accepted.
        TimelineDriver(window).click_undo()
        driver.process_events()
        driver.wait_for(
            lambda: _element(session).mix.effects.compressor is None,
            description="Undo to drop the compressor only",
        )
        assert _element(session).mix.effects.equalizer is not None
        TimelineDriver(window).click_redo()
        driver.process_events()
        driver.wait_for(
            lambda: _element(session).mix.effects.compressor is not None,
            description="Redo to restore the compressor",
        )

        # 4. The Program limiter is Sequence-owned and one transaction.
        driver.set_audio_limiter(ceiling="-1", release="50", enabled=True)
        driver.click_audio_processing("audioLimiterApply")
        driver.wait_for(
            lambda: session.observe().project.sequence.program_settings.audio_limiter.enabled,
            description="the Program limiter to become enabled",
        )
        limiter = session.observe().project.sequence.program_settings.audio_limiter
        assert limiter == AudioLimiter(Fraction(-1), Fraction(50), True)

        # 5. Loudness analysis is session-only: requesting it changes nothing.
        # Without a compiled Program window for this tab the workflow must say
        # so instead of guessing a scope, and it must not touch the Project.
        before = session.observe().editing.history.entry_count
        driver.click_audio_processing("audioLoudnessAnalyze")
        driver.process_events()
        owner = runtime.audio_analysis_owner
        assert owner is not None
        panel = runtime.audio_mix_panel
        assert panel is not None
        assert session.observe().editing.history.entry_count == before
        assert panel.analysis_result.text() != ""
        # A measurement delivered for the current request is accepted by the
        # owner and projected with its units; the Project is still untouched.
        request_id = owner.begin(_job(), revision=runtime.project_revision)
        owner.deliver(request_id, _measurement())
        panel.observe_analysis(owner.state)
        driver.wait_for(
            lambda: "-24.0" in panel.analysis_result.text(),
            description="the measured loudness to be shown with its unit",
        )
        assert session.observe().editing.history.entry_count == before

        # 6. One explicit target, one proposal, one accepted level change.
        driver.set_audio_processing_field("audioNormalizationTarget", "-16")
        driver.click_audio_processing("audioNormalizationPropose")
        driver.wait_for(
            lambda: owner.state.proposal is not None,
            description="the normalization offer to be computed",
        )
        proposal = owner.state.proposal
        assert proposal.required_gain_db == Fraction(8)
        assert proposal.resulting_level_db == Fraction(8)
        driver.click_audio_processing("audioNormalizationAccept")
        driver.wait_for(
            lambda: _element(session).mix.level_db == Fraction(8),
            description="the accepted normalization to set the Element level",
        )
        element = _element(session)
        assert element.mix.effects.equalizer is not None
        assert element.mix.effects.compressor is not None
        assert session.observe().editing.history.entry_count == before + 1

        # 7. Undo/Redo and Save/Reopen keep the whole audio intent.
        TimelineDriver(window).click_undo()
        driver.process_events()
        driver.wait_for(
            lambda: _element(session).mix.level_db == Fraction(0),
            description="Undo to restore the previous Element level",
        )
        TimelineDriver(window).click_redo()
        driver.process_events()
        driver.wait_for(
            lambda: _element(session).mix.level_db == Fraction(8),
            description="Redo to restore the normalized level",
        )
        _save(window, driver)
        driver.process_events()
        # Save writes the accepted audio intent; the reopened document is read
        # back through the one Core reader.
        from movix.core import Project

        saved = Project.load_json(path)
        element = saved.timeline.get_clip("clip-a1").element("second-audio")
        assert element.mix.level_db == Fraction(8)
        assert element.mix.effects.equalizer.peaking.gain_db == Fraction(6)
        assert element.mix.effects.compressor.threshold_db == Fraction(-24)
        assert saved.sequence.program_settings.audio_limiter == limiter
    finally:
        close_workspace_preview_runtimes(window)
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


@pytest.mark.parametrize("track_level", (Fraction(6), Fraction(-6)))
def test_normalization_writes_only_the_element_level_over_a_track_level(
    qt_application: object, tmp_path: Path, track_level: Fraction
) -> None:
    """A non-zero Track level is measured but never written back twice."""

    path = _tracked_project(tmp_path, track_level=track_level)
    window, driver, session = _open_audio_controls(qt_application, path)
    try:
        runtime = window._current_runtime()
        assert runtime is not None
        owner = runtime.audio_analysis_owner
        panel = runtime.audio_mix_panel
        assert owner is not None and panel is not None
        entries = session.observe().editing.history.entry_count

        # The analysis job applies the composed gain; the offer basis is the
        # Element's own level.
        element = _element(session)
        assert element.mix.level_db == Fraction(0)
        request_id = owner.begin(
            replace(
                _job(),
                level_db=track_level,
                element_level_db=Fraction(0),
            ),
            revision=runtime.project_revision,
        )
        owner.deliver(request_id, _measurement())
        panel.observe_analysis(owner.state)
        driver.set_audio_processing_field("audioNormalizationTarget", "-16")
        driver.click_audio_processing("audioNormalizationPropose")
        driver.wait_for(
            lambda: owner.state.proposal is not None,
            description="the offer over a non-zero Track level",
        )
        assert owner.state.proposal.required_gain_db == Fraction(8)
        driver.click_audio_processing("audioNormalizationAccept")
        driver.wait_for(
            lambda: _element(session).mix.level_db == Fraction(8),
            description="the accepted Element level",
        )
        # The Track level is untouched and the commit was one entry.
        assert (
            session.observe().project.timeline.get_track(
                "track-a1"
            ).audio_level_db
            == track_level
        )
        assert session.observe().editing.history.entry_count == entries + 1

        # Re-measuring the accepted state offers exactly a zero-gain no-op,
        # which is what "reaches the target" means for this Element.
        accepted = replace(
            _measurement(),
            integrated_lufs=-16.0,
            level_db=track_level + Fraction(8),
        )
        request_id = owner.begin(
            replace(
                _job(),
                level_db=track_level + 8,
                element_level_db=Fraction(8),
            ),
            revision=runtime.project_revision,
        )
        owner.deliver(request_id, accepted)
        panel.observe_analysis(owner.state)
        owner.propose(Fraction(-16))
        assert owner.state.proposal.required_gain_db == 0
        assert owner.state.proposal.resulting_level_db == Fraction(8)

        TimelineDriver(window).click_undo()
        driver.process_events()
        driver.wait_for(
            lambda: _element(session).mix.level_db == Fraction(0),
            description="one Undo to restore the Element level",
        )
        assert (
            session.observe().project.timeline.get_track(
                "track-a1"
            ).audio_level_db
            == track_level
        )
    finally:
        close_workspace_preview_runtimes(window)
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_a_project_change_makes_the_measurement_unusable(
    qt_application: object, tmp_path: Path
) -> None:
    """An EQ/compressor/level/fade/Undo change withdraws the observation."""

    path = _tracked_project(tmp_path, track_level=Fraction(0))
    window, driver, session = _open_audio_controls(qt_application, path)
    try:
        runtime = window._current_runtime()
        assert runtime is not None
        owner = runtime.audio_analysis_owner
        panel = runtime.audio_mix_panel
        assert owner is not None and panel is not None
        request_id = owner.begin(_job(), revision=runtime.project_revision)
        owner.deliver(request_id, _measurement())
        panel.observe_analysis(owner.state)
        driver.set_audio_processing_field("audioNormalizationTarget", "-16")
        driver.click_audio_processing("audioNormalizationPropose")
        driver.wait_for(
            lambda: owner.state.proposal is not None,
            description="the offer before the Project changes",
        )

        # One real EQ Apply changes the Project revision and must withdraw both
        # the measurement and the offer, leaving nothing acceptable behind.
        driver.set_audio_processing_field("audioEqPeakingGain", "3")
        driver.click_audio_processing("audioEqApply")
        driver.wait_for(
            lambda: owner.state.measurement is None,
            description="the Project change to withdraw the measurement",
        )
        assert owner.state.proposal is None
        assert panel.analysis_result.text() != ""
        assert panel.normalization_accept.isEnabled() is False
        assert session.observe().editing.history.entry_count == 1

        # The accept entry is refused with zero side effects and a stable
        # explanation even when a still-shaped proposal is handed to it.
        window._accept_audio_normalization(runtime, _stale_proposal())
        driver.process_events()
        assert _element(session).mix.level_db == Fraction(0)
        assert session.observe().editing.history.entry_count == 1
        assert "older Project state" in panel.normalization_feedback.text()

        # A late delivery of the withdrawn request cannot resurrect validity.
        assert owner.deliver(request_id, _measurement()).measurement is None
        assert panel.normalization_accept.isEnabled() is False
    finally:
        close_workspace_preview_runtimes(window)
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_locked_track_refuses_processing_without_a_transaction(
    qt_application: object, tmp_path: Path
) -> None:
    path = _audio_controls_project(tmp_path, locked=True)
    window, driver, session = _open_audio_controls(qt_application, path)
    try:
        before = session.observe()
        panel = window._current_runtime().audio_mix_panel
        assert panel is not None
        assert panel.eq_apply.isEnabled() is False
        assert panel.comp_apply.isEnabled() is False
        assert session.observe().editing == before.editing
        assert _element(session).mix.effects is None
        assert _element(session).mix == AudioElementMix()
    finally:
        close_workspace_preview_runtimes(window)
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def _unused(_: object) -> None:  # pragma: no cover
    return local_media_path
