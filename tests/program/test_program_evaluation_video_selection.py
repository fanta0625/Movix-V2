from __future__ import annotations

from dataclasses import FrozenInstanceError
from fractions import Fraction

import pytest

import movix.program as program
import movix.program.evaluation as evaluation
from movix.core import (
    ConformPolicy,
    CoreError,
    ErrorCode,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    MediaClip,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ResolvedVideoContent,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
    create_project_semantic_snapshot,
    resolve_video_at,
)
from movix.program.evaluation import (
    _ProgramEvaluationAdmission,
    _ProgramEvaluationScope,
    _ProgramVideoIntervalSelection,
    _ProgramVideoSelection,
    _admit_program_evaluation,
    _build_program_evaluation_scope,
    _build_program_header,
    _collect_program_candidate_boundaries,
    _select_top_visible_video,
    _select_video_intervals,
)
from movix.program.models import (
    PROGRAM_SEMANTICS_VERSION,
    FullProgramQuery,
    ProgramAlignment,
    ProgramBackground,
    ProgramEvaluationMode,
    ProgramFitMode,
    ProgramInputCorrelation,
    ProgramRangeRequest,
    ProgramTimeQuery,
)


_DEFAULT_CANVAS = ProgramCanvas(1_920, 1_080, Fraction(1, 1))


def _make_project(
    *,
    edit_rate: FrameRate = FrameRate(25, 1),
    canvas: ProgramCanvas = _DEFAULT_CANVAS,
    source_rate: FrameRate | None = FrameRate(25, 1),
    stream_duration: Time = Time.seconds(20),
    display_transform: VideoDisplayTransform = VideoDisplayTransform(),
) -> Project:
    project = Project.create(
        name="Program video selection",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate=edit_rate,
            canvas=canvas,
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/program/media/camera.mov",
        ),
        streams=(
            VideoStream(
                id="video-1",
                duration=stream_duration,
                frame_rate=source_rate,
                display_transform=display_transform,
            ),
        ),
    )
    return project


def _insert_video(
    project: Project,
    *,
    track_id: str,
    clip_id: str,
    at: Time,
    duration: Time,
    source_start: Time = Time.zero(),
    conform: ConformPolicy = ConformPolicy.NONE,
) -> MediaClip:
    editor = project.edit_timeline(project.timeline.id)
    if not any(track.id == track_id for track in project.timeline.tracks):
        editor.add_track(
            track_id=track_id,
            name=track_id,
            kind=TrackKind.VIDEO,
        )
    return editor.insert_media_clip(
        track_id=track_id,
        asset_id="asset-1",
        stream_id="video-1",
        at=at,
        source_range=TimeRange(source_start, duration),
        conform=conform,
        clip_id=clip_id,
    )


def _correlation(project: Project) -> ProgramInputCorrelation:
    return ProgramInputCorrelation(
        session_id="session-1",
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
        project_revision=9,
        project_snapshot=create_project_semantic_snapshot(project),
    )


def _admit(
    project: Project,
    query: FullProgramQuery | ProgramTimeQuery | ProgramRangeRequest,
) -> _ProgramEvaluationAdmission:
    result = _admit_program_evaluation(
        project,
        correlation=_correlation(project),
        query=query,
    )
    assert isinstance(result, _ProgramEvaluationAdmission)
    return result


def _assert_selection_matches_core(
    admission: _ProgramEvaluationAdmission,
    at: Time,
) -> _ProgramVideoSelection:
    selected = _select_top_visible_video(admission, at=at)
    assert selected is not None
    resolved = resolve_video_at(
        admission.project,
        admission.project.timeline.id,
        selected.frame_time,
    )
    assert isinstance(resolved, ResolvedVideoContent)
    layer = resolved.visible
    assert (
        selected.track.id,
        selected.clip.id,
        selected.asset.id,
        selected.stream.id,
        selected.source_time,
        selected.sample_time,
        selected.source_frame,
        selected.conform,
    ) == (
        layer.track_id,
        layer.clip_id,
        layer.asset_id,
        layer.stream_id,
        layer.source_time,
        layer.sample_time,
        layer.source_frame,
        layer.conform,
    )
    return selected


@pytest.mark.parametrize(
    "canvas",
    (
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ProgramCanvas(1_080, 1_920, Fraction(4, 3)),
    ),
)
def test_header_preserves_program_settings_and_fixed_canvas_intent(
    canvas: ProgramCanvas,
) -> None:
    project = _make_project(
        edit_rate=FrameRate(30_000, 1_001),
        canvas=canvas,
    )
    admission = _admit(project, FullProgramQuery())

    header = _build_program_header(admission)

    settings = project.sequence.program_settings
    assert header.semantics_version == PROGRAM_SEMANTICS_VERSION
    assert header.program_start == Time.zero()
    assert header.content_end == header.eos == project.timeline.duration
    assert header.edit_rate is settings.edit_rate
    assert header.canvas_intent.canvas is settings.canvas
    assert header.canvas_intent.canvas == canvas
    assert header.canvas_intent.fit_mode is ProgramFitMode.FIT
    assert header.canvas_intent.alignment is ProgramAlignment.CENTER
    assert header.canvas_intent.background is ProgramBackground.BLACK
    assert header.canvas_intent.crop is False
    assert header.canvas_intent.stretch is False


def test_empty_full_and_time_scopes_do_not_fabricate_ranges_or_frames() -> None:
    project = _make_project()
    full = _admit(project, FullProgramQuery())
    at_zero = _admit(project, ProgramTimeQuery(Time.zero()))
    after = _admit(project, ProgramTimeQuery(Time.seconds(3)))

    full_scope = _build_program_evaluation_scope(full)
    zero_scope = _build_program_evaluation_scope(at_zero)
    after_scope = _build_program_evaluation_scope(after)

    assert full_scope == _ProgramEvaluationScope(
        mode=ProgramEvaluationMode.FULL,
        time_range=None,
        at=None,
    )
    assert zero_scope.time_range is None
    assert zero_scope.at == Time.zero()
    assert after_scope.time_range is None
    assert after_scope.at == Time.seconds(3)
    assert _collect_program_candidate_boundaries(full, scope=full_scope) == ()
    assert _select_video_intervals(full, scope=full_scope) == ()
    assert _select_top_visible_video(at_zero, at=zero_scope.at) is None
    assert _select_top_visible_video(after, at=after_scope.at) is None


def test_non_empty_full_range_eos_and_after_eos_scopes_are_exact() -> None:
    project = _make_project()
    _insert_video(
        project,
        track_id="v1",
        clip_id="clip-1",
        at=Time.seconds(1),
        duration=Time.seconds(2),
    )
    full = _admit(project, FullProgramQuery())
    range_request = ProgramRangeRequest(Time(3, 2), Time.seconds(1))
    ranged = _admit(project, range_request)
    eos = _admit(project, ProgramTimeQuery(Time.seconds(3)))
    after = _admit(project, ProgramTimeQuery(Time(301, 100)))

    full_scope = _build_program_evaluation_scope(full)
    range_scope = _build_program_evaluation_scope(ranged)
    eos_scope = _build_program_evaluation_scope(eos)
    after_scope = _build_program_evaluation_scope(after)

    assert full_scope.time_range == TimeRange(
        Time.zero(),
        Time.seconds(3),
    )
    assert full_scope.at is None
    assert range_scope.time_range is ranged.requested_range
    assert range_scope.time_range == TimeRange(
        range_request.start,
        range_request.duration,
    )
    assert eos_scope.time_range is None
    assert eos_scope.at == Time.seconds(3)
    assert after_scope.time_range is None
    assert after_scope.at == Time(301, 100)
    assert _select_top_visible_video(eos, at=eos_scope.at) is None
    assert _select_top_visible_video(after, at=after_scope.at) is None


def test_candidate_boundaries_are_exact_sorted_deduplicated_and_scope_local() -> None:
    project = _make_project()
    _insert_video(
        project,
        track_id="v1",
        clip_id="first",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )
    _insert_video(
        project,
        track_id="v1",
        clip_id="second",
        at=Time.seconds(3),
        duration=Time.seconds(1),
    )
    full = _admit(project, FullProgramQuery())
    ranged = _admit(
        project,
        ProgramRangeRequest(Time(3, 2), Time.seconds(2)),
    )
    instant = _admit(project, ProgramTimeQuery(Time(7, 4)))

    assert _collect_program_candidate_boundaries(
        full,
        scope=_build_program_evaluation_scope(full),
    ) == tuple(Time.seconds(value) for value in range(5))
    assert _collect_program_candidate_boundaries(
        ranged,
        scope=_build_program_evaluation_scope(ranged),
    ) == (
        Time(3, 2),
        Time.seconds(2),
        Time.seconds(3),
        Time(7, 2),
    )
    assert _collect_program_candidate_boundaries(
        instant,
        scope=_build_program_evaluation_scope(instant),
    ) == ()


def test_first_gap_internal_gap_and_exact_hard_cut_have_no_stale_video() -> None:
    project = _make_project()
    _insert_video(
        project,
        track_id="v1",
        clip_id="left",
        at=Time.seconds(1),
        duration=Time.seconds(1),
        source_start=Time.seconds(5),
    )
    _insert_video(
        project,
        track_id="v1",
        clip_id="right",
        at=Time.seconds(2),
        duration=Time.seconds(1),
        source_start=Time.seconds(7),
    )
    _insert_video(
        project,
        track_id="v1",
        clip_id="tail",
        at=Time.seconds(4),
        duration=Time.seconds(1),
        source_start=Time.seconds(9),
    )
    admission = _admit(project, FullProgramQuery())

    intervals = _select_video_intervals(
        admission,
        scope=_build_program_evaluation_scope(admission),
    )

    assert tuple(
        None if interval.video is None else interval.video.clip.id
        for interval in intervals
    ) == (None, "left", "right", None, "tail")
    assert tuple(interval.timeline_range for interval in intervals) == (
        TimeRange(Time.seconds(0), Time.seconds(1)),
        TimeRange(Time.seconds(1), Time.seconds(1)),
        TimeRange(Time.seconds(2), Time.seconds(1)),
        TimeRange(Time.seconds(3), Time.seconds(1)),
        TimeRange(Time.seconds(4), Time.seconds(1)),
    )
    assert intervals[0].source_range is None
    assert intervals[1].source_range == TimeRange(
        Time.seconds(5),
        Time.seconds(1),
    )
    assert intervals[3].source_range is None
    cut = _select_top_visible_video(admission, at=Time.seconds(2))
    assert cut is not None
    assert cut.clip.id == "right"
    assert _select_top_visible_video(admission, at=Time(7, 2)) is None


@pytest.mark.parametrize(
    ("lower_clip_id", "upper_clip_id"),
    (
        ("z-lower", "a-upper"),
        ("a-lower", "z-upper"),
    ),
)
def test_tuple_last_video_track_is_top_and_lower_restores_after_upper_ends(
    lower_clip_id: str,
    upper_clip_id: str,
) -> None:
    project = _make_project()
    _insert_video(
        project,
        track_id="z-bottom-track",
        clip_id=lower_clip_id,
        at=Time.zero(),
        duration=Time.seconds(4),
    )
    _insert_video(
        project,
        track_id="a-top-track",
        clip_id=upper_clip_id,
        at=Time.seconds(1),
        duration=Time.seconds(2),
        source_start=Time.seconds(10),
    )
    admission = _admit(project, FullProgramQuery())

    intervals = _select_video_intervals(
        admission,
        scope=_build_program_evaluation_scope(admission),
    )

    assert tuple(track.id for track in project.timeline.tracks) == (
        "z-bottom-track",
        "a-top-track",
    )
    assert tuple(interval.video.track.id for interval in intervals) == (
        "z-bottom-track",
        "a-top-track",
        "z-bottom-track",
    )
    assert tuple(interval.video.clip.id for interval in intervals) == (
        lower_clip_id,
        upper_clip_id,
        lower_clip_id,
    )
    assert intervals[-1].source_range == TimeRange(
        Time.seconds(3),
        Time.seconds(1),
    )


def test_arbitrary_program_time_uses_absolute_edit_frame_floor() -> None:
    transform = VideoDisplayTransform(
        rotation_degrees_cw=90,
        mirrored_horizontally=True,
    )
    project = _make_project(display_transform=transform)
    clip = _insert_video(
        project,
        track_id="v1",
        clip_id="clip-1",
        at=Time.zero(),
        duration=Time.seconds(1),
        source_start=Time.seconds(5),
    )
    admission = _admit(project, ProgramTimeQuery(Time(41, 1_000)))

    selected = _assert_selection_matches_core(
        admission,
        Time(41, 1_000),
    )

    assert selected.frame_time == Time.frames(1, FrameRate(25))
    assert selected.source_time == Time(126, 25)
    assert selected.sample_time == selected.source_time
    assert selected.source_frame == 126
    assert selected.track is project.timeline.get_track("v1")
    assert selected.clip is clip
    assert selected.asset is project.get_asset("asset-1")
    assert selected.stream is selected.asset.get_stream("video-1")
    assert selected.stream.display_transform is transform


@pytest.mark.parametrize(
    ("source_rate", "source_start", "expected_frame"),
    (
        (FrameRate(50), Time.seconds(1), 52),
        (None, Time(1, 7), None),
    ),
)
def test_conform_none_known_and_unknown_cadence_match_core(
    source_rate: FrameRate | None,
    source_start: Time,
    expected_frame: int | None,
) -> None:
    project = _make_project(source_rate=source_rate)
    _insert_video(
        project,
        track_id="v1",
        clip_id="clip-1",
        at=Time.zero(),
        duration=Time.seconds(1),
        source_start=source_start,
    )
    at = Time(41, 1_000)
    admission = _admit(project, ProgramTimeQuery(at))

    selected = _assert_selection_matches_core(admission, at)

    assert selected.conform is ConformPolicy.NONE
    assert selected.sample_time == selected.source_time
    assert selected.source_frame == expected_frame


@pytest.mark.parametrize(
    ("at", "expected_frame"),
    (
        (Time(1, 100), 0),
        (Time(2, 100), 0),
        (Time(3, 100), 1),
    ),
)
def test_nearest_frame_down_up_and_half_tie_match_core(
    at: Time,
    expected_frame: int,
) -> None:
    project = _make_project(
        edit_rate=FrameRate(100),
        source_rate=FrameRate(25),
    )
    _insert_video(
        project,
        track_id="v1",
        clip_id="clip-1",
        at=Time.zero(),
        duration=Time(1, 10),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    admission = _admit(project, ProgramTimeQuery(at))

    selected = _assert_selection_matches_core(admission, at)

    assert selected.conform is ConformPolicy.NEAREST_FRAME
    assert selected.source_frame == expected_frame
    assert selected.sample_time == Time.frames(expected_frame, FrameRate(25))


def test_nearest_frame_duration_clamp_matches_core() -> None:
    project = _make_project(
        edit_rate=FrameRate(1_000),
        source_rate=FrameRate(25),
        stream_duration=Time(11, 100),
    )
    _insert_video(
        project,
        track_id="v1",
        clip_id="clip-edge",
        at=Time.zero(),
        duration=Time(1, 1_000),
        source_start=Time(109, 1_000),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    admission = _admit(project, ProgramTimeQuery(Time.zero()))

    selected = _assert_selection_matches_core(admission, Time.zero())

    assert selected.source_time == Time(109, 1_000)
    assert selected.source_frame == 2
    assert selected.sample_time == Time.frames(2, FrameRate(25))
    assert selected.sample_time < Time(11, 100)


def test_unaligned_range_start_keeps_sequence_absolute_frame_phase() -> None:
    project = _make_project()
    _insert_video(
        project,
        track_id="v1",
        clip_id="clip-1",
        at=Time.zero(),
        duration=Time.seconds(1),
        source_start=Time.seconds(2),
    )
    request = ProgramRangeRequest(Time(61, 1_000), Time(1, 10))
    admission = _admit(project, request)

    intervals = _select_video_intervals(
        admission,
        scope=_build_program_evaluation_scope(admission),
    )

    assert len(intervals) == 1
    interval = intervals[0]
    assert interval.timeline_range == TimeRange(request.start, request.duration)
    assert interval.video is not None
    assert interval.video.frame_time == Time(1, 25)
    assert interval.video.source_time == Time(51, 25)
    assert interval.source_range == TimeRange(
        Time(2_061, 1_000),
        request.duration,
    )
    assert interval.video.source_time < interval.source_range.start


def test_unexpected_core_resolver_error_propagates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _make_project()
    _insert_video(
        project,
        track_id="v1",
        clip_id="clip-1",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    admission = _admit(project, ProgramTimeQuery(Time.zero()))
    expected = CoreError(
        ErrorCode.SOURCE_OUT_OF_BOUNDS,
        "unexpected resolver failure",
    )

    def fail(*args: object, **kwargs: object) -> object:
        raise expected

    monkeypatch.setattr(evaluation, "resolve_video_at", fail)

    with pytest.raises(CoreError) as raised:
        _select_top_visible_video(admission, at=Time.zero())
    assert raised.value is expected


def test_foundation_is_frozen_read_only_private_and_has_no_success_aggregate(
) -> None:
    project = _make_project()
    _insert_video(
        project,
        track_id="v1",
        clip_id="clip-1",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    project.history = ("existing-entry",)
    project.revision = 41
    before = create_project_semantic_snapshot(project)
    admission = _admit(project, FullProgramQuery())

    header = _build_program_header(admission)
    scope = _build_program_evaluation_scope(admission)
    boundaries = _collect_program_candidate_boundaries(admission, scope=scope)
    intervals = _select_video_intervals(admission, scope=scope)
    selected = _select_top_visible_video(admission, at=Time.zero())

    assert header.content_end == Time.seconds(1)
    assert boundaries == (Time.zero(), Time.seconds(1))
    assert len(intervals) == 1
    assert selected is not None
    assert create_project_semantic_snapshot(project) == before
    assert project.history == ("existing-entry",)
    assert project.revision == 41
    for value in (scope, selected, intervals[0]):
        assert not hasattr(value, "__dict__")
    with pytest.raises(FrozenInstanceError):
        scope.at = Time.zero()  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        selected.source_frame = 0  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        intervals[0].video = None  # type: ignore[misc]

    assert evaluation.__all__ == (
        "evaluate_full_program",
        "evaluate_program_at",
        "evaluate_program_range",
    )
    for name in (
        "_ProgramEvaluationScope",
        "_ProgramVideoSelection",
        "_ProgramVideoIntervalSelection",
        "_build_program_header",
        "_select_top_visible_video",
    ):
        assert not hasattr(program, name)
