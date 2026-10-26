"""A monitor level draft changes the real mixed Preview PCM.

Owner: ``movix.ui.qt``. The shared audio DSP is the only mixer, so this test
feeds real decoded PCM through the production ``AVPreviewCoordinator`` +
``PyAVAudioDecoderAdapter`` path and measures the accepted output blocks:

* an uncommitted Track level draft and an uncommitted Element level draft both
  change the delivered PCM by exactly the drafted dB gain;
* clearing the draft restores the accepted levels;
* the Project and the Program audio resolution (the Export source of truth)
  stay at the accepted values the whole time.

Offscreen passing is regression evidence for the shared DSP path only; it is
not physical device, speaker or DPI acceptance.
"""

from __future__ import annotations

from array import array
from fractions import Fraction
import importlib.util
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native audio module are required for Preview PCM",
)

from movix.app import (  # noqa: E402
    AVPlaybackTuning,
    AVPreviewCoordinator,
    FakeAudioDevice,
    FakePlaybackClock,
    FakeVideoDecoder,
    MonitorAudioFadeDraft,
    MonitorAudioLevelDraft,
    resolve_preview_audio_at,
)
from movix.core import (  # noqa: E402
    ClipAudioFade,
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
    TimeRange,
    create_project_semantic_snapshot,
)
from movix.core._project_codec import project_from_bytes  # noqa: E402
from movix.program import (  # noqa: E402
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from movix.ui.qt.audio_playback import PyAVAudioDecoderAdapter  # noqa: E402
from tests.ui.support.semantic import wait_for  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_PROJECT_NAME = "multi_audio_project.movix.json"
# Only multi-audio-clip-a1 (0..4 s) covers this time, and the fixture source
# carries its real signal at each whole second, so the mixed block is not silent.
_TRACK_ONLY_TIME = Time.seconds(1)
# Only multi-audio-clip-a2 (2..5 s) covers this time.
_ELEMENT_ONLY_TIME = Time.seconds(Fraction(9, 2))
_MINUS_SIX_DB = Fraction(-6)
# 10 ** (-6 / 20): the exact gain ratio an accepted -6 dB draft must produce.
_MINUS_SIX_DB_RATIO = Fraction(10) ** Fraction(-3, 10)


def _load_project():
    path = _FIXTURES / _PROJECT_NAME
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor, str(path.resolve()).replace(os.sep, "/")
    )
    return project_from_bytes(path.read_bytes(), source_context=context)


def _program(project: object) -> ProgramEvaluationSuccess:
    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "monitor-level-draft",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    return program


def _peak(blocks) -> int:
    peak = 0
    for block in blocks:
        samples = array("h")
        samples.frombytes(block.payload)
        for sample in samples:
            peak = max(peak, abs(int(sample)))
    return peak


class _Rig:
    def __init__(self, program: ProgramEvaluationSuccess) -> None:
        self.device = FakeAudioDevice()
        self.adapter = PyAVAudioDecoderAdapter()
        self.coordinator = AVPreviewCoordinator(
            program=program,
            clock=FakePlaybackClock(),
            audio_device=self.device,
            audio_decoder=self.adapter,
            video_decoder=FakeVideoDecoder(),
            tuning=AVPlaybackTuning(),
        )
        self.adapter.pcm_buffered.connect(
            self.coordinator.accept_pcm_buffered
        )

    def play_at(self, at: Time) -> int:
        """Start playback at one position and return the first PCM peak."""

        self.coordinator.seek(at)
        self.coordinator.play()
        wait_for(
            lambda: bool(self.device.accepted_blocks)
            or self.coordinator.state.error is not None,
            description="real mixed PCM to reach the device",
            timeout_ms=30_000,
        )
        assert self.coordinator.state.error is None
        return _peak(self.device.accepted_blocks)

    def draft_peak(self, draft: object) -> int:
        """Publish one draft and return the peak of the new generation's PCM."""

        state = self.coordinator.set_monitor_draft(draft)
        generation = state.generation
        wait_for(
            lambda: any(
                block.generation == generation
                for block in self.device.accepted_blocks
            )
            or self.coordinator.state.error is not None,
            description="drafted gain to reach the shared mixer",
            timeout_ms=30_000,
        )
        assert self.coordinator.state.error is None
        return _peak(
            [
                block
                for block in self.device.accepted_blocks
                if block.generation == generation
            ]
        )

    def close(self) -> None:
        self.adapter.close()
        self.coordinator.close()


def _assert_ratio(accepted: int, drafted: int) -> None:
    assert accepted > 1_000, accepted
    ratio = Fraction(drafted, accepted)
    assert abs(ratio - _MINUS_SIX_DB_RATIO) < Fraction(1, 50), (
        accepted,
        drafted,
        float(ratio),
    )


def test_track_level_draft_changes_the_real_mixed_pcm(
    qt_application: object,
) -> None:
    project = _load_project()
    program = _program(project)
    snapshot = create_project_semantic_snapshot(project)
    rig = _Rig(program)
    try:
        accepted = rig.play_at(_TRACK_ONLY_TIME)
        drafted = rig.draft_peak(
            MonitorAudioLevelDraft(
                "multi-audio-a1", level_adjustment_db=_MINUS_SIX_DB,
            )
        )
        _assert_ratio(accepted, drafted)
        # The Project and the Export source of truth never see the draft.
        assert create_project_semantic_snapshot(project) == snapshot
        resolution = resolve_preview_audio_at(program, _TRACK_ONLY_TIME)
        assert resolution.level_db == Fraction(0)
        # Clearing the draft restores the accepted level.
        restored = rig.coordinator.set_monitor_draft(None)
        wait_for(
            lambda: any(
                block.generation == restored.generation
                for block in rig.device.accepted_blocks
            ),
            description="accepted level to come back",
            timeout_ms=30_000,
        )
        restored_peak = _peak(
            [
                block
                for block in rig.device.accepted_blocks
                if block.generation == restored.generation
            ]
        )
        assert abs(
            Fraction(restored_peak, accepted) - 1
        ) < Fraction(1, 50)
    finally:
        rig.close()


def test_element_level_draft_changes_the_real_mixed_pcm(
    qt_application: object,
) -> None:
    project = _load_project()
    program = _program(project)
    snapshot = create_project_semantic_snapshot(project)
    rig = _Rig(program)
    try:
        accepted = rig.play_at(_ELEMENT_ONLY_TIME)
        drafted = rig.draft_peak(
            MonitorAudioLevelDraft(
                "multi-audio-a2",
                clip_id="multi-audio-clip-a2",
                element_id="multi-audio-clip-a2-element",
                element_level_adjustment_db=_MINUS_SIX_DB,
            )
        )
        _assert_ratio(accepted, drafted)
        assert create_project_semantic_snapshot(project) == snapshot
        # A draft naming another element does not change this contribution.
        foreign = rig.draft_peak(
            MonitorAudioLevelDraft(
                "multi-audio-a2",
                clip_id="multi-audio-clip-a1",
                element_id="multi-audio-clip-a1-element",
                element_level_adjustment_db=_MINUS_SIX_DB,
            )
        )
        assert abs(Fraction(foreign, accepted) - 1) < Fraction(1, 50)
    finally:
        rig.close()


def test_audio_fade_draft_changes_the_real_mixed_pcm(
    qt_application: object,
) -> None:
    project = _load_project()
    program = _program(project)
    snapshot = create_project_semantic_snapshot(project)
    rig = _Rig(program)
    try:
        accepted = rig.play_at(_TRACK_ONLY_TIME)
        # Clip a1 covers 0..4 s; a 4 s tail fade is 3/4 open at 1 s, so the
        # first consumed block peaks at that hand-computed gain.
        drafted = rig.draft_peak(
            MonitorAudioFadeDraft(
                "multi-audio-clip-a1",
                ClipAudioFade(fade_out=Time.seconds(4)),
                TimeRange(Time.zero(), Time.seconds(4)),
            )
        )
        ratio = Fraction(drafted, accepted)
        assert abs(ratio - Fraction(3, 4)) < Fraction(1, 50), (
            accepted,
            drafted,
            float(ratio),
        )
        # The Project and the Program resolution stay at the accepted value.
        assert create_project_semantic_snapshot(project) == snapshot
        resolution = resolve_preview_audio_at(program, _TRACK_ONLY_TIME)
        assert resolution.fade is None
        restored = rig.coordinator.set_monitor_draft(None)
        wait_for(
            lambda: any(
                block.generation == restored.generation
                for block in rig.device.accepted_blocks
            ),
            description="the accepted audio fade to come back",
            timeout_ms=30_000,
        )
    finally:
        rig.close()
