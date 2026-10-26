"""Program resolves one Clip-owned audio fade for every audio member.

The fade is not an Element parameter: a composite Clip with several Audio
Elements shares one head/tail envelope anchored to the Clip's visible program
range. Program carries that resolved value into its instant semantics, segment
spans and bounded execution window, so Preview and Export consume the same
envelope without re-deriving it.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AudioFadeEnvelope,
    AudioStream,
    ClipAudioFade,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core._clip import AudioElement, Clip
from movix.core._project_snapshot import create_project_semantic_snapshot
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    compile_program_execution_window,
    evaluate_full_program,
    evaluate_program_at,
)
from tests.core.support import local_media_target

_EDIT_RATE = FrameRate(25)


def _seconds(value) -> Time:
    return Time.seconds(value)


def _project(fade: ClipAudioFade | None) -> Project:
    project = Project.create(
        name="Audio fade program",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-fade",
        sequence_id="sequence-fade",
        timeline_id="timeline-fade",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        streams=(
            AudioStream("stream-a1", Time.seconds(20), 48_000),
            AudioStream(
                "stream-a2",
                Time.seconds(20),
                48_000,
                presentation_offset=Time.seconds(1),
            ),
        ),
        confirmed_stream_ids=("stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-fade")
    editor.add_track(track_id="track-1", name="A1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "track-1",
        Clip(
            "clip-1",
            "Shot",
            TimeRange(_seconds(2), _seconds(4)),
            (
                AudioElement(
                    "element-a1",
                    "asset-1",
                    "stream-a1",
                    TimeRange(_seconds(0), _seconds(4)),
                    TimeRange(_seconds(0), _seconds(4)),
                ),
                AudioElement(
                    "element-a2",
                    "asset-1",
                    "stream-a2",
                    TimeRange(_seconds(0), _seconds(4)),
                    TimeRange(_seconds(0), _seconds(4)),
                ),
            ),
            primary_element_id="element-a1",
            audio_fade=fade,
        ),
    )
    return project


def _correlation(project: Project) -> ProgramInputCorrelation:
    return ProgramInputCorrelation(
        session_id="session-fade",
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
        project_revision=1,
        project_snapshot=create_project_semantic_snapshot(project),
    )


def test_every_audio_member_shares_one_clip_fade_envelope() -> None:
    fade = ClipAudioFade(
        fade_in=_seconds(1), fade_out=_seconds(1)
    )
    project = _project(fade)
    program = evaluate_full_program(
        project, correlation=_correlation(project)
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    envelope = AudioFadeEnvelope(
        fade=fade, clip_range=TimeRange(_seconds(2), _seconds(4))
    )
    spans = [
        contribution
        for segment in program.semantics.segments
        for contribution in segment.audio_contributions
    ]
    assert len(spans) == 2
    assert {span.element_id for span in spans} == {
        "element-a1",
        "element-a2",
    }
    for span in spans:
        assert span.fade == envelope

    # The exact linear gain is the same for every member at one instant.
    instant = evaluate_program_at(
        project, at=_seconds(Fraction(5, 2)), correlation=_correlation(project)
    )
    assert instant.status.value == "success"
    assert len(instant.semantics.audio_contributions) == 2
    for contribution in instant.semantics.audio_contributions:
        assert contribution.fade == envelope
        assert contribution.fade_gain_at(_seconds(Fraction(5, 2))) == (
            Fraction(1, 2)
        )
        assert contribution.fade_gain_at(_seconds(4)) == 1
        assert contribution.fade_gain_at(_seconds(Fraction(11, 2))) == (
            Fraction(1, 2)
        )


def test_execution_window_carries_the_same_resolved_fade() -> None:
    fade = ClipAudioFade(fade_in=_seconds(2))
    project = _project(fade)
    program = evaluate_full_program(
        project, correlation=_correlation(project)
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    window = compile_program_execution_window(program)
    contributions = [
        contribution
        for segment in window.audio
        for contribution in segment.contributions
    ]
    assert len(contributions) == 2
    envelope = AudioFadeEnvelope(
        fade=fade, clip_range=TimeRange(_seconds(2), _seconds(4))
    )
    for contribution in contributions:
        assert contribution.fade == envelope
        assert contribution.fade.gain_at(_seconds(3)) == Fraction(1, 2)
        assert contribution.fade.gain_at(_seconds(4)) == 1


def test_clip_without_a_fade_keeps_the_neutral_envelope() -> None:
    project = _project(None)
    program = evaluate_full_program(
        project, correlation=_correlation(project)
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    window = compile_program_execution_window(program)
    for segment in window.audio:
        for contribution in segment.contributions:
            assert contribution.fade is None
