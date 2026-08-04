from __future__ import annotations

from dataclasses import FrozenInstanceError
from fractions import Fraction

import pytest

import movix.program as program
import movix.program.evaluation as evaluation
from movix.core import (
    AudioStream,
    FrameRate,
    MediaClip,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.program.evaluation import (
    _ProgramEvaluationAdmission,
    _ProgramLinkedAudioSelection,
    _ProgramVideoSelection,
    _admit_program_evaluation,
    _build_program_evaluation_scope,
    _select_audio_intervals,
    _select_exact_linked_audio,
    _select_instant_audio,
    _select_top_visible_video,
    _select_video_intervals,
)
from movix.program.models import (
    FullProgramQuery,
    ProgramAudioSilence,
    ProgramAudioSpan,
    ProgramInputCorrelation,
    ProgramInstantAudio,
    ProgramInstantSilence,
    ProgramRangeRequest,
    ProgramSilenceReason,
    ProgramSourceKey,
    ProgramTimeQuery,
)


_CANVAS = ProgramCanvas(1_920, 1_080, Fraction(1, 1))


def _make_project() -> Project:
    return Project.create(
        name="Program audio selection",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
            canvas=_CANVAS,
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )


def _video_stream_id(asset_id: str) -> str:
    return f"{asset_id}-video"


def _audio_stream_id(asset_id: str, index: int = 1) -> str:
    return f"{asset_id}-audio-{index}"


def _add_asset(
    project: Project,
    *,
    asset_id: str,
    video_offset: Time = Time.zero(),
    audio_offsets: tuple[Time, ...] = (),
) -> None:
    streams: list[VideoStream | AudioStream] = [
        VideoStream(
            id=_video_stream_id(asset_id),
            duration=Time.seconds(30),
            frame_rate=FrameRate(25, 1),
            presentation_offset=video_offset,
            binding=None,
        )
    ]
    streams.extend(
        AudioStream(
            id=_audio_stream_id(asset_id, index),
            duration=Time.seconds(30),
            sample_rate=48_000,
            presentation_offset=offset,
            binding=None,
        )
        for index, offset in enumerate(audio_offsets, start=1)
    )
    project.add_asset(
        asset_id=asset_id,
        name=asset_id,
        uri=f"media/{asset_id}.mov",
        streams=tuple(streams),
    )


def _add_track(project: Project, track_id: str, kind: TrackKind) -> None:
    project.edit_timeline(project.timeline.id).add_track(
        track_id=track_id,
        name=track_id,
        kind=kind,
    )


def _insert_video(
    project: Project,
    *,
    track_id: str,
    asset_id: str,
    clip_id: str,
    at: Time,
    duration: Time,
    source_start: Time = Time.zero(),
) -> MediaClip:
    return project.edit_timeline(project.timeline.id).insert_media_clip(
        track_id=track_id,
        asset_id=asset_id,
        stream_id=_video_stream_id(asset_id),
        at=at,
        source_range=TimeRange(source_start, duration),
        clip_id=clip_id,
    )


def _insert_pair(
    project: Project,
    *,
    video_track_id: str,
    audio_track_id: str,
    asset_id: str,
    at: Time,
    duration: Time,
    asset_source_start: Time,
    suffix: str,
) -> None:
    project.edit_timeline(project.timeline.id).insert_linked_av_clips(
        video_track_id=video_track_id,
        audio_track_id=audio_track_id,
        asset_id=asset_id,
        video_stream_id=_video_stream_id(asset_id),
        audio_stream_id=_audio_stream_id(asset_id),
        at=at,
        asset_source_range=TimeRange(asset_source_start, duration),
        video_clip_id=f"video-{suffix}",
        audio_clip_id=f"audio-{suffix}",
        link_id=f"link-{suffix}",
    )


def _correlation(project: Project) -> ProgramInputCorrelation:
    return ProgramInputCorrelation(
        session_id="session-1",
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
        project_revision=13,
        project_snapshot=create_project_semantic_snapshot(project),
    )


def _admit(
    project: Project,
    query: FullProgramQuery | ProgramRangeRequest | ProgramTimeQuery,
) -> _ProgramEvaluationAdmission:
    result = _admit_program_evaluation(
        project,
        correlation=_correlation(project),
        query=query,
    )
    assert isinstance(result, _ProgramEvaluationAdmission)
    return result


def _video_at(
    admission: _ProgramEvaluationAdmission,
    at: Time,
) -> _ProgramVideoSelection:
    video = _select_top_visible_video(admission, at=at)
    assert video is not None
    return video


def _full_audio(
    project: Project,
) -> tuple[
    _ProgramEvaluationAdmission,
    tuple[ProgramAudioSpan | ProgramAudioSilence, ...],
]:
    admission = _admit(project, FullProgramQuery())
    video_intervals = _select_video_intervals(
        admission,
        scope=_build_program_evaluation_scope(admission),
    )
    return admission, _select_audio_intervals(
        admission,
        video_intervals=video_intervals,
    )


def test_video_only_and_unlinked_assets_produce_distinct_canonical_silence(
) -> None:
    project = _make_project()
    _add_asset(project, asset_id="video-only")
    _add_asset(
        project,
        asset_id="unlinked",
        audio_offsets=(Time.zero(), Time.seconds(4)),
    )
    _add_track(project, "v1", TrackKind.VIDEO)
    _insert_video(
        project,
        track_id="v1",
        asset_id="video-only",
        clip_id="video-only-clip",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    _insert_video(
        project,
        track_id="v1",
        asset_id="unlinked",
        clip_id="unlinked-clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )

    admission, audio = _full_audio(project)

    assert audio == (
        ProgramAudioSilence(
            TimeRange(Time.zero(), Time.seconds(1)),
            ProgramSilenceReason.VIDEO_ONLY_ASSET,
        ),
        ProgramAudioSilence(
            TimeRange(Time.seconds(1), Time.seconds(1)),
            ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED,
        ),
    )
    video_only = _video_at(admission, Time(1, 2))
    unlinked = _video_at(admission, Time(3, 2))
    assert _select_exact_linked_audio(admission, video=video_only) is None
    assert _select_exact_linked_audio(admission, video=unlinked) is None
    assert _select_instant_audio(
        admission,
        at=Time(1, 2),
        video=video_only,
    ) == ProgramInstantSilence(
        ProgramSilenceReason.VIDEO_ONLY_ASSET,
        Time(1, 2),
    )
    assert _select_instant_audio(
        admission,
        at=Time(3, 2),
        video=unlinked,
    ) == ProgramInstantSilence(
        ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED,
        Time(3, 2),
    )
    assert len(
        [
            stream
            for stream in unlinked.asset.streams
            if isinstance(stream, AudioStream)
        ]
    ) == 2
    assert not hasattr(audio[1], "source")
    assert not hasattr(audio[1], "link_id")


def test_program_gap_produces_program_gap_silence() -> None:
    project = _make_project()
    _add_asset(project, asset_id="video-only")
    _add_track(project, "v1", TrackKind.VIDEO)
    _insert_video(
        project,
        track_id="v1",
        asset_id="video-only",
        clip_id="video-1",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )

    admission, audio = _full_audio(project)

    assert isinstance(audio[0], ProgramAudioSilence)
    assert audio[0].timeline_range == TimeRange(
        Time.zero(),
        Time.seconds(1),
    )
    assert audio[0].reason is ProgramSilenceReason.PROGRAM_GAP
    assert audio[1] == ProgramAudioSilence(
        TimeRange(Time.seconds(1), Time.seconds(1)),
        ProgramSilenceReason.VIDEO_ONLY_ASSET,
    )
    assert audio[1].timeline_range.end == admission.content_end
    assert _select_instant_audio(
        admission,
        at=Time(1, 2),
        video=None,
    ) == ProgramInstantSilence(
        ProgramSilenceReason.PROGRAM_GAP,
        Time(1, 2),
    )


def test_linked_interval_and_instant_preserve_exact_identity_and_mapping(
) -> None:
    project = _make_project()
    _add_asset(
        project,
        asset_id="camera",
        video_offset=Time.seconds(2),
        audio_offsets=(Time.seconds(5),),
    )
    _add_track(project, "v1", TrackKind.VIDEO)
    _add_track(project, "a1", TrackKind.AUDIO)
    _insert_pair(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="camera",
        at=Time.seconds(1),
        duration=Time.seconds(2),
        asset_source_start=Time.seconds(8),
        suffix="camera",
    )
    request = ProgramRangeRequest(Time(1_061, 1_000), Time(1, 10))
    ranged = _admit(project, request)
    video_intervals = _select_video_intervals(
        ranged,
        scope=_build_program_evaluation_scope(ranged),
    )

    audio_intervals = _select_audio_intervals(
        ranged,
        video_intervals=video_intervals,
    )

    assert len(video_intervals) == len(audio_intervals) == 1
    span = audio_intervals[0]
    assert isinstance(span, ProgramAudioSpan)
    assert span.link_id == "link-camera"
    assert span.track_id == "a1"
    assert span.clip_id == "audio-camera"
    assert span.source == ProgramSourceKey(
        "camera",
        _audio_stream_id("camera"),
        StreamKind.AUDIO,
    )
    assert span.linked_video_source == ProgramSourceKey(
        "camera",
        _video_stream_id("camera"),
        StreamKind.VIDEO,
    )
    assert span.timeline_range is video_intervals[0].timeline_range
    assert span.source_range == TimeRange(Time(3_061, 1_000), Time(1, 10))
    assert span.source_range.duration == span.timeline_range.duration

    at = Time(1_081, 1_000)
    instant_admission = _admit(project, ProgramTimeQuery(at))
    video = _video_at(instant_admission, at)
    selected = _select_exact_linked_audio(instant_admission, video=video)

    assert isinstance(selected, _ProgramLinkedAudioSelection)
    assert selected.link is project.timeline.get_av_clip_link("link-camera")
    assert selected.track is project.timeline.get_track("a1")
    assert selected.clip is project.timeline.get_item("audio-camera")
    assert selected.asset is project.get_asset("camera")
    assert selected.stream is selected.asset.get_stream(
        _audio_stream_id("camera")
    )
    assert video.stream.presentation_offset == Time.seconds(2)
    assert selected.stream.presentation_offset == Time.seconds(5)
    assert video.stream.binding is None
    assert selected.stream.binding is None

    instant = _select_instant_audio(
        instant_admission,
        at=at,
        video=video,
    )
    assert isinstance(instant, ProgramInstantAudio)
    assert instant.program_time == at
    assert instant.source_time == Time(3_081, 1_000)
    assert video.frame_time == Time(27, 25)
    frame_mapped_audio_time = selected.clip.source_range.start + (
        video.frame_time - selected.clip.timeline_range.start
    )
    assert frame_mapped_audio_time == Time(77, 25)
    assert instant.source_time != frame_mapped_audio_time
    assert (
        selected.stream.presentation_offset + instant.source_time
        == video.stream.presentation_offset
        + video.clip.source_range.start
        + (at - video.clip.timeline_range.start)
        == Time(8_081, 1_000)
    )


def test_exact_hard_cut_selects_right_video_exact_link() -> None:
    project = _make_project()
    for asset_id in ("left", "right"):
        _add_asset(
            project,
            asset_id=asset_id,
            audio_offsets=(Time.zero(),),
        )
    _add_track(project, "v1", TrackKind.VIDEO)
    _add_track(project, "a1", TrackKind.AUDIO)
    _insert_pair(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="left",
        at=Time.zero(),
        duration=Time.seconds(1),
        asset_source_start=Time.seconds(2),
        suffix="left",
    )
    _insert_pair(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="right",
        at=Time.seconds(1),
        duration=Time.seconds(1),
        asset_source_start=Time.seconds(7),
        suffix="right",
    )
    cut = Time.seconds(1)
    admission = _admit(project, ProgramTimeQuery(cut))

    video = _video_at(admission, cut)
    audio = _select_instant_audio(admission, at=cut, video=video)

    assert video.clip.id == "video-right"
    assert isinstance(audio, ProgramInstantAudio)
    assert audio.link_id == "link-right"
    assert audio.clip_id == "audio-right"
    assert audio.source.asset_id == "right"
    assert audio.source_time == Time.seconds(7)


def test_upper_unlinked_video_blocks_lower_audio_then_lower_link_restores(
) -> None:
    project = _make_project()
    _add_asset(
        project,
        asset_id="lower",
        audio_offsets=(Time.zero(),),
    )
    _add_asset(
        project,
        asset_id="upper",
        audio_offsets=(Time.zero(),),
    )
    _add_track(project, "v-bottom", TrackKind.VIDEO)
    _add_track(project, "a-lower", TrackKind.AUDIO)
    _add_track(project, "v-top", TrackKind.VIDEO)
    _insert_pair(
        project,
        video_track_id="v-bottom",
        audio_track_id="a-lower",
        asset_id="lower",
        at=Time.zero(),
        duration=Time.seconds(4),
        asset_source_start=Time.seconds(2),
        suffix="lower",
    )
    _insert_video(
        project,
        track_id="v-top",
        asset_id="upper",
        clip_id="video-upper",
        at=Time.seconds(1),
        duration=Time.seconds(2),
    )

    admission = _admit(project, FullProgramQuery())
    video_intervals = _select_video_intervals(
        admission,
        scope=_build_program_evaluation_scope(admission),
    )
    audio = _select_audio_intervals(
        admission,
        video_intervals=video_intervals,
    )

    assert tuple(interval.video.clip.id for interval in video_intervals) == (
        "video-lower",
        "video-upper",
        "video-lower",
    )
    assert isinstance(audio[0], ProgramAudioSpan)
    assert audio[0].link_id == "link-lower"
    assert audio[0].source_range == TimeRange(
        Time.seconds(2),
        Time.seconds(1),
    )
    assert audio[1] == ProgramAudioSilence(
        TimeRange(Time.seconds(1), Time.seconds(2)),
        ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED,
    )
    assert isinstance(audio[2], ProgramAudioSpan)
    assert audio[2].link_id == "link-lower"
    assert audio[2].source_range == TimeRange(
        Time.seconds(5),
        Time.seconds(1),
    )

    hidden_at = Time(3, 2)
    hidden_video = _video_at(admission, hidden_at)
    hidden_audio = _select_instant_audio(
        admission,
        at=hidden_at,
        video=hidden_video,
    )
    restored_at = Time.seconds(3)
    restored_video = _video_at(admission, restored_at)
    restored_audio = _select_instant_audio(
        admission,
        at=restored_at,
        video=restored_video,
    )
    assert hidden_video.clip.id == "video-upper"
    assert hidden_audio == ProgramInstantSilence(
        ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED,
        hidden_at,
    )
    assert restored_video.clip.id == "video-lower"
    assert isinstance(restored_audio, ProgramInstantAudio)
    assert restored_audio.link_id == "link-lower"
    assert restored_audio.source_time == Time.seconds(5)


def test_empty_eos_and_after_eos_do_not_fabricate_program_silence() -> None:
    empty = _make_project()
    empty_zero = _admit(empty, ProgramTimeQuery(Time.zero()))
    empty_after = _admit(empty, ProgramTimeQuery(Time.seconds(1)))
    empty_full = _admit(empty, FullProgramQuery())
    empty_intervals = _select_video_intervals(
        empty_full,
        scope=_build_program_evaluation_scope(empty_full),
    )

    assert empty_intervals == ()
    assert _select_audio_intervals(
        empty_full,
        video_intervals=empty_intervals,
    ) == ()
    assert _select_instant_audio(
        empty_zero,
        at=Time.zero(),
        video=None,
    ) is None
    assert _select_instant_audio(
        empty_after,
        at=Time.seconds(1),
        video=None,
    ) is None

    project = _make_project()
    _add_asset(project, asset_id="video-only")
    _add_track(project, "v1", TrackKind.VIDEO)
    _insert_video(
        project,
        track_id="v1",
        asset_id="video-only",
        clip_id="video-1",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    active = _admit(project, ProgramTimeQuery(Time.zero()))
    active_video = _video_at(active, Time.zero())
    eos = _admit(project, ProgramTimeQuery(Time.seconds(1)))
    after = _admit(project, ProgramTimeQuery(Time(101, 100)))

    assert _select_instant_audio(
        eos,
        at=Time.seconds(1),
        video=active_video,
    ) is None
    assert _select_instant_audio(
        after,
        at=Time(101, 100),
        video=None,
    ) is None


def test_audio_selection_is_frozen_read_only_private_and_leaf_only() -> None:
    project = _make_project()
    _add_asset(
        project,
        asset_id="camera",
        audio_offsets=(Time.zero(),),
    )
    _add_track(project, "v1", TrackKind.VIDEO)
    _add_track(project, "a1", TrackKind.AUDIO)
    _insert_pair(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="camera",
        at=Time.zero(),
        duration=Time.seconds(1),
        asset_source_start=Time.seconds(2),
        suffix="camera",
    )
    project.history = ("existing-entry",)
    project.revision = 41
    before = create_project_semantic_snapshot(project)
    admission = _admit(project, FullProgramQuery())
    video_intervals = _select_video_intervals(
        admission,
        scope=_build_program_evaluation_scope(admission),
    )
    video = video_intervals[0].video
    assert video is not None
    selected = _select_exact_linked_audio(
        admission,
        video=video,
    )
    audio = _select_audio_intervals(
        admission,
        video_intervals=video_intervals,
    )

    assert isinstance(selected, _ProgramLinkedAudioSelection)
    assert isinstance(audio[0], ProgramAudioSpan)
    assert create_project_semantic_snapshot(project) == before
    assert project.history == ("existing-entry",)
    assert project.revision == 41
    assert not hasattr(selected, "__dict__")
    assert not hasattr(audio[0], "__dict__")
    with pytest.raises(FrozenInstanceError):
        selected.stream = None  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        audio[0].clip_id = "replacement"  # type: ignore[misc]

    assert program.__all__ == ()
    assert evaluation.__all__ == ()
    for name in (
        "ProgramSegment",
        "ProgramInstantSemantics",
        "ProgramEvaluationSuccess",
        "evaluate_full_program",
        "evaluate_program_at",
        "evaluate_program_range",
    ):
        assert name not in vars(evaluation)
    for name in (
        "_ProgramLinkedAudioSelection",
        "_select_exact_linked_audio",
        "_select_audio_intervals",
        "_select_instant_audio",
    ):
        assert not hasattr(program, name)
