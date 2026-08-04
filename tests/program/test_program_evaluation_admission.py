from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

import movix.program as program
from movix.core import (
    AudioStream,
    ConformPolicy,
    CoreError,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectSemanticSnapshot,
    TextClip,
    Time,
    Timeline,
    TimeRange,
    Track,
    TrackKind,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.program.evaluation import (
    _ProgramEvaluationAdmission,
    _admit_program_evaluation,
)
from movix.program.models import (
    FullProgramQuery,
    ProgramContentKind,
    ProgramEvaluationInvalid,
    ProgramEvaluationStatus,
    ProgramEvaluationUnknown,
    ProgramEvaluationUnsupported,
    ProgramInputCorrelation,
    ProgramInvalidCode,
    ProgramRangeRequest,
    ProgramTimeQuery,
    ProgramUnknownCode,
    ProgramUnsupportedCode,
)


def _make_project(*, project_id: str = "project-1") -> Project:
    project = Project.create(
        name="Program admission",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id=project_id,
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        uri="media/camera.mov",
        streams=(
            VideoStream(
                id="video-1",
                duration=Time.seconds(60),
                frame_rate=FrameRate(25, 1),
            ),
            AudioStream(
                id="audio-1",
                duration=Time.seconds(60),
                sample_rate=48_000,
            ),
        ),
    )
    return project


def _make_correlation(
    project: Project,
    *,
    project_snapshot: ProjectSemanticSnapshot | None = None,
    session_id: str = "session-1",
    project_revision: int = 7,
) -> ProgramInputCorrelation:
    return ProgramInputCorrelation(
        session_id=session_id,
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
        project_revision=project_revision,
        project_snapshot=(
            create_project_semantic_snapshot(project)
            if project_snapshot is None
            else project_snapshot
        ),
    )


def _add_video_clip(
    project: Project,
    *,
    track_id: str = "video-track",
    clip_id: str = "video-clip",
    at: Time = Time.zero(),
    duration: Time = Time.seconds(10),
) -> None:
    editor = project.edit_timeline(project.timeline.id)
    if not any(track.id == track_id for track in project.timeline.tracks):
        editor.add_track(track_id=track_id, name=track_id, kind=TrackKind.VIDEO)
    editor.insert_media_clip(
        track_id=track_id,
        asset_id="asset-1",
        stream_id="video-1",
        at=at,
        source_range=TimeRange(Time.zero(), duration),
        conform=ConformPolicy.NONE,
        clip_id=clip_id,
    )


def _add_audio_clip(
    project: Project,
    *,
    track_id: str = "audio-track",
    clip_id: str = "audio-clip",
    at: Time = Time.zero(),
    duration: Time = Time.seconds(1),
) -> None:
    editor = project.edit_timeline(project.timeline.id)
    if not any(track.id == track_id for track in project.timeline.tracks):
        editor.add_track(track_id=track_id, name=track_id, kind=TrackKind.AUDIO)
    editor.insert_media_clip(
        track_id=track_id,
        asset_id="asset-1",
        stream_id="audio-1",
        at=at,
        source_range=TimeRange(Time.zero(), duration),
        clip_id=clip_id,
    )


def _add_text_clip(
    project: Project,
    *,
    track_id: str = "subtitle-track",
    clip_id: str = "text-clip",
    at: Time = Time.zero(),
    duration: Time = Time.seconds(1),
) -> None:
    editor = project.edit_timeline(project.timeline.id)
    if not any(track.id == track_id for track in project.timeline.tracks):
        editor.add_track(
            track_id=track_id,
            name=track_id,
            kind=TrackKind.SUBTITLE,
        )
    editor.insert_text_clip(
        track_id=track_id,
        text="caption",
        timeline_range=TimeRange(at, duration),
        clip_id=clip_id,
    )


def _assert_failure_shell(
    result: object,
    *,
    result_type: type,
    correlation: ProgramInputCorrelation,
    query: FullProgramQuery | ProgramTimeQuery | ProgramRangeRequest,
) -> None:
    assert isinstance(result, result_type)
    assert result.correlation is correlation
    assert result.query is query
    assert result.semantics is None
    assert result.source_dependencies == ()
    assert result.capability_requirements == ()
    assert result.issues


def test_evaluation_foundation_stays_private_and_rejects_non_project() -> None:
    project = _make_project()
    correlation = _make_correlation(project)
    query = FullProgramQuery()

    result = _admit_program_evaluation(
        object(),
        correlation=correlation,
        query=query,
    )

    _assert_failure_shell(
        result,
        result_type=ProgramEvaluationInvalid,
        correlation=correlation,
        query=query,
    )
    assert result.status is ProgramEvaluationStatus.INVALID
    assert tuple(issue.code for issue in result.issues) == (
        ProgramInvalidCode.INVALID_PROJECT_TYPE,
    )
    assert result.issues[0].path == "project"
    assert program.__all__ == ()
    assert not hasattr(program, "evaluate_full_program")
    assert not hasattr(program, "_admit_program_evaluation")


def test_core_graph_error_maps_only_stable_path_and_related_ids() -> None:
    project = _make_project()
    correlation = _make_correlation(project)
    query = ProgramTimeQuery(Time.seconds(-1))
    object.__setattr__(project.sequence, "timeline_id", "missing-graph")

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=query,
    )

    _assert_failure_shell(
        result,
        result_type=ProgramEvaluationInvalid,
        correlation=correlation,
        query=query,
    )
    assert len(result.issues) == 1
    issue = result.issues[0]
    assert issue.code is ProgramInvalidCode.CORE_GRAPH_INVALID
    assert issue.path == "sequence.timeline_id"
    assert issue.entity_id == "missing-graph"
    assert issue.related_entity_ids == ("timeline-1",)
    assert not hasattr(issue, "message")
    assert not hasattr(issue, "details")


def test_unknown_programming_error_is_not_disguised_as_core_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _make_project()
    correlation = _make_correlation(project)

    def explode() -> None:
        raise RuntimeError("programming failure")

    monkeypatch.setattr(project, "validate", explode)
    with pytest.raises(RuntimeError, match="programming failure"):
        _admit_program_evaluation(
            project,
            correlation=correlation,
            query=FullProgramQuery(),
        )


def test_snapshot_mismatch_is_typed_and_echoes_inputs() -> None:
    project = _make_project()
    other = _make_project(project_id="project-other")
    correlation = _make_correlation(
        project,
        project_snapshot=create_project_semantic_snapshot(other),
    )
    query = FullProgramQuery()

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=query,
    )

    _assert_failure_shell(
        result,
        result_type=ProgramEvaluationInvalid,
        correlation=correlation,
        query=query,
    )
    assert tuple(issue.code for issue in result.issues) == (
        ProgramInvalidCode.PROJECT_SNAPSHOT_MISMATCH,
    )
    assert result.issues[0].path == "correlation.project_snapshot"
    assert result.issues[0].expected_id is None
    assert result.issues[0].actual_id is None


def test_snapshot_comparison_checks_full_bytes_even_when_hashes_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.core._project_semantic_snapshot as snapshot_module

    class FixedDigest:
        def hexdigest(self) -> str:
            return "0" * 64

    monkeypatch.setattr(
        snapshot_module.hashlib,
        "sha256",
        lambda value: FixedDigest(),
    )
    project = _make_project()
    other = _make_project(project_id="project-other")
    project_snapshot = create_project_semantic_snapshot(project)
    other_snapshot = create_project_semantic_snapshot(other)
    assert project_snapshot.sha256 == other_snapshot.sha256
    assert project_snapshot.normalized_bytes != other_snapshot.normalized_bytes
    correlation = _make_correlation(project, project_snapshot=other_snapshot)

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )

    assert isinstance(result, ProgramEvaluationInvalid)
    assert tuple(issue.code for issue in result.issues) == (
        ProgramInvalidCode.PROJECT_SNAPSHOT_MISMATCH,
    )


@pytest.mark.parametrize(
    ("field_name", "wrong_id", "expected_code", "expected_path", "actual_id"),
    (
        (
            "project_id",
            "wrong-project",
            ProgramInvalidCode.PROJECT_ID_MISMATCH,
            "project.id",
            "project-1",
        ),
        (
            "sequence_id",
            "wrong-sequence",
            ProgramInvalidCode.SEQUENCE_ID_MISMATCH,
            "sequence.id",
            "sequence-1",
        ),
        (
            "graph_id",
            "wrong-graph",
            ProgramInvalidCode.GRAPH_ID_MISMATCH,
            "timeline.id",
            "timeline-1",
        ),
    ),
)
def test_each_identity_mismatch_is_typed(
    field_name: str,
    wrong_id: str,
    expected_code: ProgramInvalidCode,
    expected_path: str,
    actual_id: str,
) -> None:
    project = _make_project()
    exact = _make_correlation(project)
    correlation = replace(exact, **{field_name: wrong_id})

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )

    assert isinstance(result, ProgramEvaluationInvalid)
    assert len(result.issues) == 1
    issue = result.issues[0]
    assert issue.code is expected_code
    assert issue.path == expected_path
    assert issue.expected_id == wrong_id
    assert issue.actual_id == actual_id


def test_snapshot_and_all_identity_mismatches_are_collected_and_sorted() -> None:
    project = _make_project()
    other = _make_project(project_id="snapshot-other")
    correlation = replace(
        _make_correlation(project),
        project_id="wrong-project",
        sequence_id="wrong-sequence",
        graph_id="wrong-graph",
        project_snapshot=create_project_semantic_snapshot(other),
    )

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )

    assert isinstance(result, ProgramEvaluationInvalid)
    assert tuple(issue.code for issue in result.issues) == (
        ProgramInvalidCode.PROJECT_SNAPSHOT_MISMATCH,
        ProgramInvalidCode.PROJECT_ID_MISMATCH,
        ProgramInvalidCode.SEQUENCE_ID_MISMATCH,
        ProgramInvalidCode.GRAPH_ID_MISMATCH,
    )
    assert tuple(issue.path for issue in result.issues) == (
        "correlation.project_snapshot",
        "project.id",
        "sequence.id",
        "timeline.id",
    )


@pytest.mark.parametrize(
    ("empty", "query", "expected_codes"),
    (
        (
            False,
            ProgramTimeQuery(Time.seconds(-1)),
            (ProgramInvalidCode.NEGATIVE_TIME,),
        ),
        (
            False,
            ProgramRangeRequest(Time.zero(), Time.zero()),
            (ProgramInvalidCode.RANGE_EMPTY,),
        ),
        (
            False,
            ProgramRangeRequest(Time.zero(), Time.seconds(-1)),
            (ProgramInvalidCode.RANGE_REVERSED,),
        ),
        (
            False,
            ProgramRangeRequest(Time.seconds(-1), Time.seconds(1)),
            (ProgramInvalidCode.NEGATIVE_TIME,),
        ),
        (
            True,
            ProgramRangeRequest(Time.zero(), Time.seconds(1)),
            (ProgramInvalidCode.RANGE_STARTS_AT_OR_AFTER_EOS,),
        ),
        (
            False,
            ProgramRangeRequest(Time.seconds(10), Time.seconds(1)),
            (ProgramInvalidCode.RANGE_STARTS_AT_OR_AFTER_EOS,),
        ),
        (
            False,
            ProgramRangeRequest(Time.seconds(11), Time.seconds(1)),
            (ProgramInvalidCode.RANGE_STARTS_AT_OR_AFTER_EOS,),
        ),
        (
            False,
            ProgramRangeRequest(Time.seconds(9), Time.seconds(2)),
            (ProgramInvalidCode.RANGE_CROSSES_EOS,),
        ),
        (
            False,
            ProgramRangeRequest(Time.seconds(-1), Time.zero()),
            (ProgramInvalidCode.RANGE_EMPTY, ProgramInvalidCode.NEGATIVE_TIME),
        ),
        (
            True,
            ProgramRangeRequest(Time.seconds(-1), Time.seconds(1)),
            (
                ProgramInvalidCode.RANGE_STARTS_AT_OR_AFTER_EOS,
                ProgramInvalidCode.NEGATIVE_TIME,
            ),
        ),
    ),
)
def test_query_admission_rejects_all_invalid_boundaries_without_partial_result(
    empty: bool,
    query: ProgramTimeQuery | ProgramRangeRequest,
    expected_codes: tuple[ProgramInvalidCode, ...],
) -> None:
    project = _make_project()
    if not empty:
        _add_video_clip(project)
    correlation = _make_correlation(project)

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=query,
    )

    _assert_failure_shell(
        result,
        result_type=ProgramEvaluationInvalid,
        correlation=correlation,
        query=query,
    )
    assert tuple(issue.code for issue in result.issues) == expected_codes
    if isinstance(query, ProgramRangeRequest) and query.duration <= Time.zero():
        assert all(issue.time_range is None for issue in result.issues)


@pytest.mark.parametrize(
    "query",
    (
        FullProgramQuery(),
        ProgramTimeQuery(Time.zero()),
        ProgramTimeQuery(Time.seconds(10)),
        ProgramTimeQuery(Time.seconds(11)),
        ProgramRangeRequest(Time.seconds(9), Time.seconds(1)),
    ),
)
def test_supported_graph_produces_only_private_admitted_context(
    query: FullProgramQuery | ProgramTimeQuery | ProgramRangeRequest,
) -> None:
    project = _make_project()
    _add_video_clip(project)
    correlation = _make_correlation(project)

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=query,
    )

    assert isinstance(result, _ProgramEvaluationAdmission)
    assert result.project is project
    assert result.correlation is correlation
    assert result.query is query
    assert result.project_snapshot == correlation.project_snapshot
    assert result.content_end == Time.seconds(10)
    assert result.requested_range == (
        TimeRange(query.start, query.duration)
        if isinstance(query, ProgramRangeRequest)
        else None
    )
    assert not hasattr(result, "status")
    assert not hasattr(result, "semantics")


def test_text_clip_is_unsupported_for_the_whole_graph() -> None:
    project = _make_project()
    _add_text_clip(project, clip_id="text-1")
    correlation = _make_correlation(project)
    query = FullProgramQuery()

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=query,
    )

    _assert_failure_shell(
        result,
        result_type=ProgramEvaluationUnsupported,
        correlation=correlation,
        query=query,
    )
    assert result.status is ProgramEvaluationStatus.UNSUPPORTED
    assert tuple(issue.code for issue in result.issues) == (
        ProgramUnsupportedCode.TEXT_CLIP,
    )
    assert result.issues[0].entity_id == "text-1"


def test_audio_only_timeline_has_one_issue_with_all_audio_ids() -> None:
    project = _make_project()
    _add_audio_clip(project, clip_id="𐀀", at=Time.zero())
    _add_audio_clip(project, clip_id="A", at=Time.seconds(2))
    correlation = _make_correlation(project)

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )

    assert isinstance(result, ProgramEvaluationUnsupported)
    assert len(result.issues) == 1
    issue = result.issues[0]
    assert issue.code is ProgramUnsupportedCode.AUDIO_ONLY_PROGRAM
    assert issue.path == "timelines.timeline-1"
    assert issue.entity_id == "timeline-1"
    assert issue.detected_content_kind is ProgramContentKind.AUDIO_ONLY
    assert issue.related_entity_ids == ("A", "𐀀")


def test_video_with_each_independent_audio_clip_is_unsupported() -> None:
    project = _make_project()
    _add_video_clip(project)
    _add_audio_clip(project, clip_id="audio-2", at=Time.seconds(2))
    _add_audio_clip(project, clip_id="audio-1", at=Time.zero())
    correlation = _make_correlation(project)

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )

    assert isinstance(result, ProgramEvaluationUnsupported)
    assert tuple(issue.code for issue in result.issues) == (
        ProgramUnsupportedCode.INDEPENDENT_AUDIO_CLIP,
        ProgramUnsupportedCode.INDEPENDENT_AUDIO_CLIP,
    )
    assert tuple(issue.entity_id for issue in result.issues) == (
        "audio-1",
        "audio-2",
    )
    assert all(
        issue.detected_content_kind is ProgramContentKind.AUDIO_ONLY
        for issue in result.issues
    )


def test_linked_audio_is_not_classified_as_independent() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="video-track",
        name="V1",
        kind=TrackKind.VIDEO,
    )
    editor.add_track(
        track_id="audio-track",
        name="A1",
        kind=TrackKind.AUDIO,
    )
    editor.insert_linked_av_clips(
        video_track_id="video-track",
        audio_track_id="audio-track",
        asset_id="asset-1",
        video_stream_id="video-1",
        audio_stream_id="audio-1",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(5)),
        video_clip_id="video-linked",
        audio_clip_id="audio-linked",
        link_id="link-1",
    )
    correlation = _make_correlation(project)

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )

    assert isinstance(result, _ProgramEvaluationAdmission)


class _FutureTextClip(TextClip):
    __slots__ = ()


class _FutureTrackKind(str):
    @property
    def value(self) -> str:
        return str(self)


def _make_future_object_with_text_project() -> Project:
    project = _make_project()
    future = _FutureTextClip(
        id="future-object",
        name="Future",
        text="future",
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    known = TextClip(
        id="known-text",
        name="Known",
        text="known",
        timeline_range=TimeRange(Time.seconds(1), Time.seconds(1)),
    )
    track = Track(
        id="subtitle-track",
        name="S1",
        kind=TrackKind.SUBTITLE,
        items=(known, future),
    )
    current = project.timeline
    project._replace_timeline(
        Timeline(
            id=current.id,
            name=current.name,
            tracks=(track,),
            metadata=current.metadata,
        )
    )
    return project


def test_future_core_object_test_seam_wins_over_known_unsupported() -> None:
    project = _make_future_object_with_text_project()
    project.validate()
    correlation = _make_correlation(project)
    query = FullProgramQuery()

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=query,
    )

    _assert_failure_shell(
        result,
        result_type=ProgramEvaluationUnknown,
        correlation=correlation,
        query=query,
    )
    assert result.status is ProgramEvaluationStatus.UNKNOWN
    assert tuple(issue.code for issue in result.issues) == (
        ProgramUnknownCode.UNRECOGNIZED_CORE_OBJECT,
    )
    assert result.issues[0].entity_id == "future-object"
    assert "known-text" not in tuple(
        issue.entity_id for issue in result.issues
    )


def test_future_closed_enum_test_seam_is_typed_unknown() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    track = editor.add_track(
        track_id="future-track",
        name="Future",
        kind=TrackKind.SUBTITLE,
    )
    object.__setattr__(track, "kind", _FutureTrackKind("future_kind"))
    project.validate()
    correlation = _make_correlation(project)

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )

    assert isinstance(result, ProgramEvaluationUnknown)
    assert len(result.issues) == 1
    issue = result.issues[0]
    assert issue.code is ProgramUnknownCode.UNRECOGNIZED_CORE_ENUM
    assert issue.path == "timelines.timeline-1.tracks.future-track.kind"
    assert issue.entity_id == "future-track"


def test_query_invalid_wins_over_unknown_and_unsupported() -> None:
    project = _make_future_object_with_text_project()
    correlation = _make_correlation(project)
    query = ProgramTimeQuery(Time.seconds(-1))

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=query,
    )

    assert isinstance(result, ProgramEvaluationInvalid)
    assert tuple(issue.code for issue in result.issues) == (
        ProgramInvalidCode.NEGATIVE_TIME,
    )


def test_core_invalid_wins_over_query_unknown_and_unsupported() -> None:
    project = _make_future_object_with_text_project()
    correlation = _make_correlation(project)
    object.__setattr__(project.sequence, "timeline_id", "missing-graph")

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=ProgramTimeQuery(Time.seconds(-1)),
    )

    assert isinstance(result, ProgramEvaluationInvalid)
    assert tuple(issue.code for issue in result.issues) == (
        ProgramInvalidCode.CORE_GRAPH_INVALID,
    )


@pytest.mark.parametrize("at", (Time.seconds(1), Time.seconds(100)))
def test_time_at_or_after_eos_still_scans_whole_graph(at: Time) -> None:
    project = _make_project()
    _add_text_clip(project)
    correlation = _make_correlation(project)

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=ProgramTimeQuery(at),
    )

    assert isinstance(result, ProgramEvaluationUnsupported)
    assert tuple(issue.code for issue in result.issues) == (
        ProgramUnsupportedCode.TEXT_CLIP,
    )


@pytest.mark.parametrize("supported", (True, False))
def test_admission_is_read_only_for_successful_and_failed_graphs(
    supported: bool,
) -> None:
    project = _make_project()
    if supported:
        _add_video_clip(project)
    else:
        _add_text_clip(project)
    project.history = ("existing-entry",)
    project.revision = 41
    before = create_project_semantic_snapshot(project)
    correlation = _make_correlation(
        project,
        project_snapshot=before,
        session_id="session-exact",
        project_revision=41,
    )
    query = FullProgramQuery()

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=query,
    )

    assert create_project_semantic_snapshot(project) == before
    assert project.history == ("existing-entry",)
    assert project.revision == 41
    assert result.correlation is correlation
    assert result.query is query


def _make_independent_audio_order_project(order: tuple[str, ...]) -> Project:
    project = _make_project()
    _add_video_clip(project)
    for clip_id in order:
        _add_audio_clip(
            project,
            track_id=f"audio-{clip_id}",
            clip_id=clip_id,
        )
    return project


def test_issue_order_ignores_discovery_order_and_uses_unicode_scalar_order() -> None:
    discovery_order = ("𐀀", "中", "Ω", "A")
    left = _make_independent_audio_order_project(discovery_order)
    right = _make_independent_audio_order_project(
        tuple(reversed(discovery_order))
    )

    left_result = _admit_program_evaluation(
        left,
        correlation=_make_correlation(left),
        query=FullProgramQuery(),
    )
    right_result = _admit_program_evaluation(
        right,
        correlation=_make_correlation(right),
        query=FullProgramQuery(),
    )

    assert isinstance(left_result, ProgramEvaluationUnsupported)
    assert isinstance(right_result, ProgramEvaluationUnsupported)
    assert left_result.issues == right_result.issues
    assert tuple(issue.entity_id for issue in left_result.issues) == (
        "A",
        "Ω",
        "中",
        "𐀀",
    )
