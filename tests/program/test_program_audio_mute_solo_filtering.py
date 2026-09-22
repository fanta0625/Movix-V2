"""Program contribution filtering for persistent Clip/Track mute and Track solo."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AudioStream,
    ConformPolicy,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core._clip import AudioElement, Clip
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramInputCorrelation,
    ProgramRangeRequest,
    evaluate_full_program,
    evaluate_program_at,
    evaluate_program_range,
)


def _make_project() -> Project:
    project = Project.create(
        name="Audio mute solo program",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Audio",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/program/media/audio.mov",
        ),
        streams=(
            AudioStream(
                id="audio-1",
                duration=Time.seconds(60),
                sample_rate=48_000,
            ),
        ),
    )
    return project


def _add_audio_track(project: Project, track_id: str, *, soloed: bool = False) -> None:
    project.edit_timeline(project.timeline.id).add_track(
        track_id=track_id,
        name=track_id,
        kind=TrackKind.MEDIA,
        soloed=soloed,
    )


def _add_audio_clip(
    project: Project,
    *,
    track_id: str,
    clip_id: str,
    muted: bool = False,
    at: Time = Time.zero(),
    duration: Time = Time.seconds(2),
) -> None:
    element = AudioElement(
        f"{clip_id}-element",
        "asset-1",
        "audio-1",
        TimeRange(Time.zero(), duration),
        TimeRange(Time.zero(), duration),
        ConformPolicy.NONE,
        muted=muted,
    )
    clip = Clip(
        clip_id,
        clip_id,
        TimeRange(at, duration),
        (element,),
        primary_element_id=element.id,
    )
    project.edit_timeline(project.timeline.id).insert_clip(track_id, clip)


def _correlation(project: Project) -> ProgramInputCorrelation:
    return ProgramInputCorrelation(
        session_id="session-1",
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
        project_revision=1,
        project_snapshot=create_project_semantic_snapshot(project),
    )


def _full(project: Project):
    return evaluate_full_program(project, correlation=_correlation(project))


def _contributions(result) -> tuple[tuple[str, ...], ...]:
    return tuple(
        tuple(contribution.clip_id for contribution in segment.audio_contributions)
        for segment in result.semantics.segments
    )


def _has_kind(result, kind: ProgramCapabilityKind) -> bool:
    return any(
        requirement.kind is kind
        for requirement in result.capability_requirements
    )


def test_clip_mute_filters_only_that_clip() -> None:
    project = _make_project()
    _add_audio_track(project, "a1")
    _add_audio_clip(project, track_id="a1", clip_id="clip-1")
    _add_audio_clip(
        project,
        track_id="a1",
        clip_id="clip-2",
        at=Time.seconds(2),
    )

    result = _full(project)
    assert result.status.value == "success"
    assert _contributions(result) == (("clip-1",), ("clip-2",))

    project.edit_timeline(project.timeline.id).set_element_muted("clip-1", "clip-1-element", True)
    muted = _full(project)
    assert muted.status.value == "success"
    assert _contributions(muted) == ((), ("clip-2",))


def test_track_mute_filters_the_whole_track() -> None:
    project = _make_project()
    _add_audio_track(project, "a1")
    _add_audio_clip(project, track_id="a1", clip_id="clip-1")

    project.edit_timeline(project.timeline.id).set_track_muted("a1", True)
    result = _full(project)
    assert result.status.value == "success"
    assert _contributions(result) == ((),)
    assert _has_kind(result, ProgramCapabilityKind.CANONICAL_SILENCE)


def test_single_solo_filters_other_tracks_and_keeps_content_eos() -> None:
    project = _make_project()
    _add_audio_track(project, "a1")
    _add_audio_track(project, "a2", soloed=True)
    _add_audio_clip(project, track_id="a1", clip_id="clip-1")
    _add_audio_clip(project, track_id="a2", clip_id="clip-2")

    result = _full(project)
    assert result.status.value == "success"
    assert _contributions(result) == (("clip-2",),)
    assert result.semantics.header.eos == Time.seconds(2)


def test_multiple_solos_are_additive() -> None:
    project = _make_project()
    _add_audio_track(project, "a1", soloed=True)
    _add_audio_track(project, "a2", soloed=True)
    _add_audio_track(project, "a3")
    _add_audio_clip(project, track_id="a1", clip_id="clip-1")
    _add_audio_clip(project, track_id="a2", clip_id="clip-2")
    _add_audio_clip(project, track_id="a3", clip_id="clip-3")

    result = _full(project)
    assert result.status.value == "success"
    assert _contributions(result) == (("clip-1", "clip-2"),)


def test_mute_wins_over_solo_and_clip_mute_still_applies() -> None:
    project = _make_project()
    _add_audio_track(project, "a1", soloed=True)
    _add_audio_track(project, "a2", soloed=True)
    _add_audio_clip(project, track_id="a1", clip_id="clip-1", muted=True)
    _add_audio_clip(project, track_id="a2", clip_id="clip-2")
    project.edit_timeline(project.timeline.id).set_track_muted("a1", True)

    result = _full(project)
    assert result.status.value == "success"
    assert _contributions(result) == (("clip-2",),)
    track = project.timeline.get_track("a1")
    assert track.muted is True
    assert track.soloed is True
    assert (
        project.timeline.get_clip("clip-1").element("clip-1-element").muted
        is True
    )


def test_empty_solo_track_filters_every_other_audio_track() -> None:
    project = _make_project()
    _add_audio_track(project, "a1")
    _add_audio_track(project, "a2", soloed=True)
    _add_audio_clip(project, track_id="a1", clip_id="clip-1")

    result = _full(project)
    assert result.status.value == "success"
    assert _contributions(result) == ((),)


def test_full_range_and_instant_share_one_filtered_result() -> None:
    project = _make_project()
    _add_audio_track(project, "a1")
    _add_audio_track(project, "a2", soloed=True)
    _add_audio_clip(project, track_id="a1", clip_id="clip-1")
    _add_audio_clip(project, track_id="a2", clip_id="clip-2")

    full = _full(project)
    instant = evaluate_program_at(
        project,
        correlation=_correlation(project),
        at=Time.seconds(1),
    )
    assert tuple(
        contribution.clip_id
        for contribution in instant.semantics.audio_contributions
    ) == ("clip-2",)
    assert full.semantics.header.eos == instant.semantics.header.eos
    contribution = instant.semantics.audio_contributions[0]
    assert contribution.source.asset_id == "asset-1"
    assert contribution.source.stream_id == "audio-1"
    assert contribution.track_id == "a2"


def test_multi_contribution_blocking_and_recovery() -> None:
    project = _make_project()
    _add_audio_track(project, "a1")
    _add_audio_track(project, "a2")
    _add_audio_clip(project, track_id="a1", clip_id="clip-1")
    _add_audio_clip(project, track_id="a2", clip_id="clip-2")
    editor = project.edit_timeline(project.timeline.id)

    two = _full(project)
    assert _has_kind(two, ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX)

    editor.set_track_muted("a1", True)
    one = _full(project)
    assert _contributions(one) == (("clip-2",),)
    assert not _has_kind(one, ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX)

    editor.set_track_muted("a2", True)
    zero = _full(project)
    assert _contributions(zero) == ((),)
    assert _has_kind(zero, ProgramCapabilityKind.CANONICAL_SILENCE)

    editor.set_track_muted("a1", False)
    editor.set_track_muted("a2", False)
    restored = _full(project)
    assert _contributions(restored) == (("clip-1", "clip-2"),)


def test_solo_scope_is_not_limited_to_query_range() -> None:
    project = _make_project()
    _add_audio_track(project, "a1")
    _add_audio_track(project, "a2", soloed=True)
    _add_audio_clip(project, track_id="a1", clip_id="clip-1")
    _add_audio_clip(
        project,
        track_id="a2",
        clip_id="clip-2",
        at=Time.seconds(5),
    )

    result = evaluate_program_range(
        project,
        correlation=_correlation(project),
        request=ProgramRangeRequest(Time.zero(), Time.seconds(2)),
    )
    assert result.status.value == "success"
    assert _contributions(result) == ((),)
    assert _has_kind(result, ProgramCapabilityKind.CANONICAL_SILENCE)
