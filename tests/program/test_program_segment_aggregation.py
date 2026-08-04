from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

import movix.program as program
import movix.program.evaluation as evaluation
from movix.core import (
    Project,
    Time,
    TimeRange,
    TrackKind,
    create_project_semantic_snapshot,
)
from movix.program.evaluation import (
    _ProgramVideoIntervalSelection,
    _build_full_program_semantics,
    _build_program_evaluation_scope,
    _build_program_segments,
    _build_range_program_semantics,
    _merge_program_segments,
    _program_segments_can_merge,
    _select_audio_intervals,
    _select_top_visible_video,
    _select_video_intervals,
)
from movix.program.models import (
    FullProgramQuery,
    ProgramAudioSilence,
    ProgramAudioSpan,
    ProgramContentKind,
    ProgramFullSemantics,
    ProgramRangeRequest,
    ProgramRangeSemantics,
    ProgramSegment,
    ProgramSilenceReason,
)
from tests.program.test_program_evaluation_audio_selection import (
    _add_asset,
    _add_track,
    _admit,
    _insert_pair,
    _insert_video,
    _make_project,
)


def _assert_exact_partition(
    segments: tuple[ProgramSegment, ...],
    expected_range: TimeRange,
) -> None:
    assert segments
    expected_start = expected_range.start
    for segment in segments:
        assert segment.timeline_range.start == expected_start
        assert segment.timeline_range.duration > Time.zero()
        expected_start = segment.timeline_range.end
    assert expected_start == expected_range.end


def _make_mixed_program() -> Project:
    project = _make_project()
    _add_asset(project, asset_id="video-only")
    _add_asset(
        project,
        asset_id="unlinked",
        audio_offsets=(Time.zero(), Time.seconds(4)),
    )
    _add_asset(
        project,
        asset_id="linked",
        video_offset=Time.seconds(2),
        audio_offsets=(Time.seconds(5),),
    )
    _add_track(project, "v1", TrackKind.VIDEO)
    _add_track(project, "a1", TrackKind.AUDIO)
    _insert_video(
        project,
        track_id="v1",
        asset_id="video-only",
        clip_id="video-only-clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
        source_start=Time.seconds(5),
    )
    _insert_video(
        project,
        track_id="v1",
        asset_id="unlinked",
        clip_id="unlinked-clip",
        at=Time.seconds(3),
        duration=Time.seconds(1),
        source_start=Time.seconds(7),
    )
    _insert_pair(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="linked",
        at=Time.seconds(4),
        duration=Time.seconds(1),
        asset_source_start=Time.seconds(8),
        suffix="linked",
    )
    return project


def _make_clipped_range_program() -> Project:
    project = _make_project()
    _add_asset(
        project,
        asset_id="first",
        video_offset=Time.seconds(1),
        audio_offsets=(Time.zero(),),
    )
    _add_asset(
        project,
        asset_id="second",
        audio_offsets=(Time.zero(),),
    )
    _add_track(project, "v1", TrackKind.VIDEO)
    _add_track(project, "a1", TrackKind.AUDIO)
    _insert_pair(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="first",
        at=Time.zero(),
        duration=Time.seconds(2),
        asset_source_start=Time.seconds(3),
        suffix="first",
    )
    _insert_pair(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="second",
        at=Time.seconds(3),
        duration=Time.seconds(2),
        asset_source_start=Time.seconds(7),
        suffix="second",
    )
    return project


def test_empty_full_semantics_has_exact_private_empty_shape() -> None:
    project = _make_project()
    admission = _admit(project, FullProgramQuery())

    semantics = _build_full_program_semantics(admission)

    assert isinstance(semantics, ProgramFullSemantics)
    assert semantics.header.eos == Time.zero()
    assert semantics.is_empty is True
    assert semantics.segments == ()
    assert not hasattr(semantics, "__dict__")
    with pytest.raises(FrozenInstanceError):
        semantics.is_empty = False  # type: ignore[misc]


def test_full_segments_cover_all_content_kinds_and_strictly_partition_program(
) -> None:
    project = _make_mixed_program()
    admission = _admit(project, FullProgramQuery())

    semantics = _build_full_program_semantics(admission)

    assert semantics.is_empty is False
    assert semantics.header.content_end == semantics.header.eos == Time.seconds(5)
    _assert_exact_partition(
        semantics.segments,
        TimeRange(Time.zero(), Time.seconds(5)),
    )
    assert tuple(segment.content_kind for segment in semantics.segments) == (
        ProgramContentKind.GAP,
        ProgramContentKind.VIDEO_ONLY,
        ProgramContentKind.GAP,
        ProgramContentKind.VIDEO_ONLY,
        ProgramContentKind.VIDEO_AUDIO,
    )

    first_gap, video_only, internal_gap, unlinked, linked = semantics.segments
    assert first_gap.video is None
    assert isinstance(first_gap.audio, ProgramAudioSilence)
    assert first_gap.audio.reason is ProgramSilenceReason.PROGRAM_GAP
    assert video_only.video is not None
    assert video_only.video.clip_id == "video-only-clip"
    assert video_only.video.source_range == TimeRange(
        Time.seconds(5),
        Time.seconds(1),
    )
    assert isinstance(video_only.audio, ProgramAudioSilence)
    assert video_only.audio.reason is ProgramSilenceReason.VIDEO_ONLY_ASSET
    assert isinstance(internal_gap.audio, ProgramAudioSilence)
    assert internal_gap.audio.reason is ProgramSilenceReason.PROGRAM_GAP
    assert unlinked.video is not None
    assert unlinked.video.source_range == TimeRange(
        Time.seconds(7),
        Time.seconds(1),
    )
    assert isinstance(unlinked.audio, ProgramAudioSilence)
    assert (
        unlinked.audio.reason
        is ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED
    )
    assert linked.video is not None
    assert linked.video.clip_id == "video-linked"
    assert linked.video.source_range == TimeRange(
        Time.seconds(6),
        Time.seconds(1),
    )
    assert isinstance(linked.audio, ProgramAudioSpan)
    assert linked.audio.link_id == "link-linked"
    assert linked.audio.source_range == TimeRange(
        Time.seconds(3),
        Time.seconds(1),
    )
    for segment in semantics.segments:
        assert segment.audio.timeline_range == segment.timeline_range
        if segment.video is not None:
            assert segment.video.timeline_range == segment.timeline_range


def test_range_scope_clips_ends_and_preserves_exact_partition() -> None:
    project = _make_clipped_range_program()
    request = ProgramRangeRequest(Time(1, 2), Time.seconds(4))
    admission = _admit(project, request)

    semantics = _build_range_program_semantics(admission)

    assert isinstance(semantics, ProgramRangeSemantics)
    assert semantics.requested_range is admission.requested_range
    assert semantics.requested_range == TimeRange(
        Time(1, 2),
        Time.seconds(4),
    )
    assert semantics.header.eos == Time.seconds(5)
    _assert_exact_partition(semantics.segments, semantics.requested_range)
    assert tuple(segment.content_kind for segment in semantics.segments) == (
        ProgramContentKind.VIDEO_AUDIO,
        ProgramContentKind.GAP,
        ProgramContentKind.VIDEO_AUDIO,
    )
    first, gap, last = semantics.segments
    assert first.timeline_range == TimeRange(
        Time(1, 2),
        Time(3, 2),
    )
    assert first.video is not None
    assert first.video.source_range == TimeRange(
        Time(5, 2),
        Time(3, 2),
    )
    assert isinstance(first.audio, ProgramAudioSpan)
    assert first.audio.source_range == TimeRange(
        Time(7, 2),
        Time(3, 2),
    )
    assert gap.timeline_range == TimeRange(
        Time.seconds(2),
        Time.seconds(1),
    )
    assert last.timeline_range == TimeRange(
        Time.seconds(3),
        Time(3, 2),
    )
    assert last.video is not None
    assert last.video.source_range == TimeRange(
        Time.seconds(7),
        Time(3, 2),
    )


def test_range_ending_at_eos_has_no_eos_segment() -> None:
    project = _make_clipped_range_program()
    request = ProgramRangeRequest(Time(7, 2), Time(3, 2))
    admission = _admit(project, request)

    semantics = _build_range_program_semantics(admission)

    assert semantics.requested_range is admission.requested_range
    assert semantics.requested_range.end == semantics.header.eos
    _assert_exact_partition(semantics.segments, semantics.requested_range)
    assert len(semantics.segments) == 1
    segment = semantics.segments[0]
    assert segment.timeline_range.end == semantics.header.eos
    assert segment.timeline_range.duration == Time(3, 2)


def test_unaligned_range_start_keeps_exact_raw_video_and_audio_mapping() -> None:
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
        at=Time.zero(),
        duration=Time.seconds(2),
        asset_source_start=Time.seconds(8),
        suffix="camera",
    )
    request = ProgramRangeRequest(Time(61, 1_000), Time(1, 10))
    admission = _admit(project, request)

    semantics = _build_range_program_semantics(admission)

    assert semantics.requested_range is admission.requested_range
    assert len(semantics.segments) == 1
    segment = semantics.segments[0]
    assert segment.timeline_range == semantics.requested_range
    assert segment.video is not None
    assert segment.video.source_range == TimeRange(
        Time(6_061, 1_000),
        Time(1, 10),
    )
    assert segment.video.source_range.start != Time(151, 25)
    assert isinstance(segment.audio, ProgramAudioSpan)
    assert segment.audio.source_range == TimeRange(
        Time(3_061, 1_000),
        Time(1, 10),
    )


@pytest.mark.parametrize(
    ("bottom_track_id", "top_track_id"),
    (
        ("z-bottom-下层", "a-top-上层"),
        ("a-bottom-下层", "z-top-上层"),
    ),
)
def test_hidden_lower_boundaries_merge_one_unchanged_linked_program_fact(
    bottom_track_id: str,
    top_track_id: str,
) -> None:
    project = _make_project()
    _add_asset(project, asset_id="下层素材")
    _add_asset(
        project,
        asset_id="顶部素材Ω",
        video_offset=Time.seconds(2),
        audio_offsets=(Time.seconds(5),),
    )
    _add_track(project, bottom_track_id, TrackKind.VIDEO)
    _add_track(project, top_track_id, TrackKind.VIDEO)
    _add_track(project, "音频轨β", TrackKind.AUDIO)
    _insert_pair(
        project,
        video_track_id=top_track_id,
        audio_track_id="音频轨β",
        asset_id="顶部素材Ω",
        at=Time.zero(),
        duration=Time.seconds(4),
        asset_source_start=Time.seconds(8),
        suffix="顶部片段Ω",
    )
    _insert_video(
        project,
        track_id=bottom_track_id,
        asset_id="下层素材",
        clip_id="lower-boundary-a",
        at=Time.seconds(1),
        duration=Time.seconds(2),
    )
    admission = _admit(project, FullProgramQuery())
    raw_intervals = _select_video_intervals(
        admission,
        scope=_build_program_evaluation_scope(admission),
    )

    semantics = _build_full_program_semantics(admission)

    assert len(raw_intervals) == 3
    assert all(
        interval.video is not None
        and interval.video.track.id == top_track_id
        and interval.video.clip.id == "video-顶部片段Ω"
        for interval in raw_intervals
    )
    assert len(semantics.segments) == 1
    segment = semantics.segments[0]
    assert segment.timeline_range == TimeRange(
        Time.zero(),
        Time.seconds(4),
    )
    assert segment.video is not None
    assert segment.video.track_id == top_track_id
    assert segment.video.clip_id == "video-顶部片段Ω"
    assert segment.video.source_range == TimeRange(
        Time.seconds(6),
        Time.seconds(4),
    )
    assert isinstance(segment.audio, ProgramAudioSpan)
    assert segment.audio.link_id == "link-顶部片段Ω"
    assert segment.audio.source_range == TimeRange(
        Time.seconds(3),
        Time.seconds(4),
    )


def test_restored_lower_link_does_not_merge_across_upper_unlinked_segment(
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

    semantics = _build_full_program_semantics(admission)

    assert tuple(segment.content_kind for segment in semantics.segments) == (
        ProgramContentKind.VIDEO_AUDIO,
        ProgramContentKind.VIDEO_ONLY,
        ProgramContentKind.VIDEO_AUDIO,
    )
    first, upper, restored = semantics.segments
    assert isinstance(first.audio, ProgramAudioSpan)
    assert first.audio.link_id == "link-lower"
    assert isinstance(upper.audio, ProgramAudioSilence)
    assert upper.audio.reason is ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED
    assert isinstance(restored.audio, ProgramAudioSpan)
    assert restored.audio.link_id == "link-lower"
    assert first.timeline_range.end == upper.timeline_range.start
    assert upper.timeline_range.end == restored.timeline_range.start


def test_hard_cut_different_video_clips_never_merge_with_continuous_source(
) -> None:
    project = _make_project()
    _add_asset(project, asset_id="camera")
    _add_track(project, "v1", TrackKind.VIDEO)
    _insert_video(
        project,
        track_id="v1",
        asset_id="camera",
        clip_id="clip-left",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    _insert_video(
        project,
        track_id="v1",
        asset_id="camera",
        clip_id="clip-right",
        at=Time.seconds(1),
        duration=Time.seconds(1),
        source_start=Time.seconds(1),
    )
    admission = _admit(project, FullProgramQuery())

    semantics = _build_full_program_semantics(admission)

    assert len(semantics.segments) == 2
    left, right = semantics.segments
    assert left.video is not None and right.video is not None
    assert left.video.source == right.video.source
    assert left.video.source_range.end == right.video.source_range.start
    assert left.video.clip_id == "clip-left"
    assert right.video.clip_id == "clip-right"
    assert not _program_segments_can_merge(left, right)


def test_adjacent_different_links_never_merge_with_continuous_sources() -> None:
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
        suffix="left",
    )
    _insert_pair(
        project,
        video_track_id="v1",
        audio_track_id="a1",
        asset_id="camera",
        at=Time.seconds(1),
        duration=Time.seconds(1),
        asset_source_start=Time.seconds(3),
        suffix="right",
    )
    admission = _admit(project, FullProgramQuery())

    semantics = _build_full_program_semantics(admission)

    assert len(semantics.segments) == 2
    left, right = semantics.segments
    assert isinstance(left.audio, ProgramAudioSpan)
    assert isinstance(right.audio, ProgramAudioSpan)
    assert left.video is not None and right.video is not None
    assert left.video.source_range.end == right.video.source_range.start
    assert left.audio.source_range.end == right.audio.source_range.start
    assert left.audio.link_id == "link-left"
    assert right.audio.link_id == "link-right"
    assert not _program_segments_can_merge(left, right)


def test_silence_reason_change_prevents_merge_for_otherwise_same_mapping(
) -> None:
    project = _make_project()
    _add_asset(project, asset_id="camera")
    _add_track(project, "v1", TrackKind.VIDEO)
    _insert_video(
        project,
        track_id="v1",
        asset_id="camera",
        clip_id="clip-1",
        at=Time.zero(),
        duration=Time.seconds(2),
        source_start=Time.seconds(5),
    )
    admission = _admit(project, FullProgramQuery())
    video = _select_top_visible_video(admission, at=Time.zero())
    assert video is not None
    left_range = TimeRange(Time.zero(), Time.seconds(1))
    right_range = TimeRange(Time.seconds(1), Time.seconds(1))
    video_intervals = (
        _ProgramVideoIntervalSelection(
            left_range,
            video,
            TimeRange(Time.seconds(5), Time.seconds(1)),
        ),
        _ProgramVideoIntervalSelection(
            right_range,
            video,
            TimeRange(Time.seconds(6), Time.seconds(1)),
        ),
    )
    audio_leaves = (
        ProgramAudioSilence(
            left_range,
            ProgramSilenceReason.VIDEO_ONLY_ASSET,
        ),
        ProgramAudioSilence(
            right_range,
            ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED,
        ),
    )

    segments = _build_program_segments(
        video_intervals=video_intervals,
        audio_leaves=audio_leaves,
    )

    assert len(segments) == 2
    assert not _program_segments_can_merge(segments[0], segments[1])
    with pytest.raises(ValueError):
        _merge_program_segments(segments[0], segments[1])


@pytest.mark.parametrize("discontinuous_source", ("video", "audio"))
def test_discontinuous_source_mapping_prevents_merge(
    discontinuous_source: str,
) -> None:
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
        duration=Time.seconds(2),
        asset_source_start=Time.seconds(2),
        suffix="camera",
    )
    admission = _admit(project, FullProgramQuery())
    video = _select_top_visible_video(admission, at=Time.zero())
    assert video is not None
    left_range = TimeRange(Time.zero(), Time.seconds(1))
    right_range = TimeRange(Time.seconds(1), Time.seconds(1))
    video_intervals = (
        _ProgramVideoIntervalSelection(
            left_range,
            video,
            TimeRange(Time.seconds(2), Time.seconds(1)),
        ),
        _ProgramVideoIntervalSelection(
            right_range,
            video,
            TimeRange(Time.seconds(3), Time.seconds(1)),
        ),
    )
    audio_leaves = _select_audio_intervals(
        admission,
        video_intervals=video_intervals,
    )
    assert all(isinstance(audio, ProgramAudioSpan) for audio in audio_leaves)

    if discontinuous_source == "video":
        video_intervals = (
            video_intervals[0],
            replace(
                video_intervals[1],
                source_range=TimeRange(
                    Time.seconds(4),
                    Time.seconds(1),
                ),
            ),
        )
    else:
        audio_leaves = (
            audio_leaves[0],
            replace(
                audio_leaves[1],
                source_range=TimeRange(
                    Time.seconds(4),
                    Time.seconds(1),
                ),
            ),
        )

    segments = _build_program_segments(
        video_intervals=video_intervals,
        audio_leaves=audio_leaves,
    )

    assert len(segments) == 2
    assert not _program_segments_can_merge(segments[0], segments[1])


def test_aggregation_is_frozen_read_only_private_and_has_no_instant_success(
) -> None:
    project = _make_mixed_program()
    project.history = ("existing-entry",)
    project.revision = 51
    before = create_project_semantic_snapshot(project)
    admission = _admit(project, FullProgramQuery())

    semantics = _build_full_program_semantics(admission)

    assert create_project_semantic_snapshot(project) == before
    assert project.history == ("existing-entry",)
    assert project.revision == 51
    assert not hasattr(semantics, "__dict__")
    assert not hasattr(semantics.segments[0], "__dict__")
    with pytest.raises(FrozenInstanceError):
        semantics.segments = ()  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        semantics.segments[0].audio = None  # type: ignore[misc]

    assert program.__all__ == ()
    assert evaluation.__all__ == ()
    for name in (
        "ProgramVideoSpan",
        "ProgramSegment",
        "ProgramFullSemantics",
        "ProgramRangeSemantics",
        "ProgramInstantSemantics",
        "ProgramEvaluationSuccess",
        "evaluate_full_program",
        "evaluate_program_at",
        "evaluate_program_range",
    ):
        assert name not in vars(evaluation)
    for name in (
        "_build_program_segment",
        "_build_program_segments",
        "_build_full_program_semantics",
        "_build_range_program_semantics",
    ):
        assert not hasattr(program, name)
