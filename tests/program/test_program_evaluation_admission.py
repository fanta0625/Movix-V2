from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

import movix.program as program
from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    CoreError,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core._clip import (
    AudioElement,
    Clip,
    ClipCompositing,
    SubtitleElement,
    VideoElement,
)
from movix.core import Project
from movix.core._timeline import Timeline, Track
from movix.core._project_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from movix.program.evaluation import (
    _ProgramEvaluationAdmission,
    _V0_1_CONFORM_POLICIES,
    _V0_1_STREAM_KINDS,
    _V0_1_TRACK_KINDS,
    _V0_1_VIDEO_FRAME_RATE_MODES,
    _admit_program_evaluation,
    _append_unknown_enum,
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
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/program/media/camera.mov",
        ),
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
        editor.add_track(track_id=track_id, name=track_id, kind=TrackKind.MEDIA)
    element = VideoElement(
        f"{clip_id}-element",
        "asset-1",
        "video-1",
        TimeRange(Time.zero(), duration),
        TimeRange(Time.zero(), duration),
        ConformPolicy.NONE,
    )
    editor.insert_clip(
        track_id,
        Clip(
            clip_id,
            clip_id,
            TimeRange(at, duration),
            (element,),
            primary_element_id=element.id,
            compositing=ClipCompositing(),
        ),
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
        editor.add_track(track_id=track_id, name=track_id, kind=TrackKind.MEDIA)
    element = AudioElement(
        f"{clip_id}-element",
        "asset-1",
        "audio-1",
        TimeRange(Time.zero(), duration),
        TimeRange(Time.zero(), duration),
        ConformPolicy.NONE,
    )
    editor.insert_clip(
        track_id,
        Clip(
            clip_id,
            clip_id,
            TimeRange(at, duration),
            (element,),
            primary_element_id=element.id,
        ),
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
    element = SubtitleElement(
        f"{clip_id}-element",
        "caption",
        TimeRange(Time.zero(), duration),
    )
    editor.insert_clip(
        track_id,
        Clip(
            clip_id,
            clip_id,
            TimeRange(at, duration),
            (element,),
            primary_element_id=element.id,
        ),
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
    assert callable(program.evaluate_full_program)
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
    assert issue.entity_id == "sequence-1"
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
    import movix.core._project_snapshot as snapshot_module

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
    assert result.issues[0].entity_id == "text-1-element"


def test_audio_only_timeline_is_admitted() -> None:
    project = _make_project()
    _add_audio_clip(project, clip_id="𐀀", at=Time.zero())
    _add_audio_clip(project, clip_id="A", at=Time.seconds(2))
    correlation = _make_correlation(project)

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )

    assert isinstance(result, _ProgramEvaluationAdmission)
    assert result.content_end == Time.seconds(3)


def test_video_with_each_independent_audio_clip_is_admitted() -> None:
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

    assert isinstance(result, _ProgramEvaluationAdmission)


def test_linked_audio_is_admitted_without_link_specific_program_issue() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="video-track",
        name="V1",
        kind=TrackKind.MEDIA,
    )
    range_5s = TimeRange(Time.zero(), Time.seconds(5))
    video_element = VideoElement(
        "video-linked-element",
        "asset-1",
        "video-1",
        range_5s,
        range_5s,
        ConformPolicy.NONE,
    )
    audio_element = AudioElement(
        "audio-linked-element",
        "asset-1",
        "audio-1",
        range_5s,
        range_5s,
        ConformPolicy.NONE,
    )
    editor.insert_clip(
        "video-track",
        Clip(
            "video-linked",
            "video-linked",
            range_5s,
            (video_element, audio_element),
            primary_element_id=video_element.id,
            compositing=ClipCompositing(),
        ),
    )
    correlation = _make_correlation(project)

    result = _admit_program_evaluation(
        project,
        correlation=correlation,
        query=FullProgramQuery(),
    )

    assert isinstance(result, _ProgramEvaluationAdmission)


class _FutureClip(Clip):
    __slots__ = ()


def _future_str_enum_member(
    enum_type: type[object],
    *,
    name: str,
    value: str,
) -> object:
    """Create an unregistered, exact-type member as a forward-Core seam."""

    member = str.__new__(enum_type, value)
    member._name_ = name  # type: ignore[attr-defined]
    member._value_ = value  # type: ignore[attr-defined]
    assert type(member) is enum_type
    return member


def _subtitle_clip(clip_id: str, *, at: Time, text: str) -> Clip:
    element = SubtitleElement(
        f"{clip_id}-element", text, TimeRange(Time.zero(), Time.seconds(1))
    )
    return Clip(
        clip_id,
        clip_id,
        TimeRange(at, Time.seconds(1)),
        (element,),
        primary_element_id=element.id,
    )


def _make_future_object_with_text_project() -> Project:
    project = _make_project()
    known = _subtitle_clip("known-text", at=Time.seconds(1), text="known")
    future = _FutureClip(
        "future-object",
        "Future",
        TimeRange(Time.zero(), Time.seconds(1)),
        _subtitle_clip("future-object", at=Time.zero(), text="future").elements,
        primary_element_id="future-object-element",
    )
    track = Track(
        "subtitle-track",
        "S1",
        TrackKind.SUBTITLE,
        (known, future),
    )
    current = project.timeline
    project._replace_timeline(
        Timeline(
            current.id,
            current.name,
            (track,),
            current.metadata,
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
    future_kind = _future_str_enum_member(
        TrackKind,
        name="FUTURE_KIND",
        value="future_kind",
    )
    object.__setattr__(track, "kind", future_kind)
    assert type(track.kind) is TrackKind
    assert all(track.kind is not member for member in (
        TrackKind.MEDIA,
        TrackKind.MEDIA,
        TrackKind.SUBTITLE,
    ))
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


@pytest.mark.parametrize(
    ("enum_type", "known_members"),
    (
        (TrackKind, _V0_1_TRACK_KINDS),
        (StreamKind, _V0_1_STREAM_KINDS),
        (VideoFrameRateMode, _V0_1_VIDEO_FRAME_RATE_MODES),
        (ConformPolicy, _V0_1_CONFORM_POLICIES),
    ),
)
def test_all_v0_1_core_enum_whitelists_reject_exact_type_future_members(
    enum_type: type[object],
    known_members: tuple[object, ...],
) -> None:
    issues = []
    future_member = _future_str_enum_member(
        enum_type,
        name="FUTURE_MEMBER",
        value=f"future_{enum_type.__name__.lower()}",
    )

    _append_unknown_enum(
        issues,
        value=future_member,
        expected_type=enum_type,
        known_members=known_members,
        path="test.enum",
        entity_id="future-enum",
    )

    assert len(issues) == 1
    assert issues[0].code is ProgramUnknownCode.UNRECOGNIZED_CORE_ENUM


def test_all_exact_type_future_core_enums_stop_before_evaluation() -> None:
    track_project = _make_project()
    track = track_project.edit_timeline(
        track_project.timeline.id
    ).add_track(
        track_id="future-track",
        name="Future",
        kind=TrackKind.SUBTITLE,
    )
    object.__setattr__(
        track,
        "kind",
        _future_str_enum_member(
            TrackKind,
            name="FUTURE_SUBTITLE",
            value=TrackKind.SUBTITLE.value,
        ),
    )

    stream_kind_project = _make_project()
    stream_kind_video = stream_kind_project.get_asset(
        "asset-1"
    ).get_stream("video-1")
    assert isinstance(stream_kind_video, VideoStream)
    binding = ContainerStreamBinding(0, StreamKind.VIDEO)
    object.__setattr__(
        binding,
        "kind",
        _future_str_enum_member(
            StreamKind,
            name="FUTURE_VIDEO",
            value=StreamKind.VIDEO.value,
        ),
    )
    object.__setattr__(stream_kind_video, "binding", binding)

    frame_rate_project = _make_project()
    frame_rate_video = frame_rate_project.get_asset(
        "asset-1"
    ).get_stream("video-1")
    assert isinstance(frame_rate_video, VideoStream)
    object.__setattr__(
        frame_rate_video,
        "frame_rate_mode",
        _future_str_enum_member(
            VideoFrameRateMode,
            name="FUTURE_CONSTANT",
            value=VideoFrameRateMode.CONSTANT.value,
        ),
    )

    conform_project = _make_project()
    _add_video_clip(conform_project)
    conform_clip = conform_project.timeline.get_clip("video-clip")
    object.__setattr__(
        conform_clip.element("video-clip-element"),
        "conform",
        _future_str_enum_member(
            ConformPolicy,
            name="FUTURE_NONE",
            value=ConformPolicy.NONE.value,
        ),
    )

    cases = (
        (track_project, "timelines.timeline-1.tracks.future-track.kind"),
        (
            stream_kind_project,
            "assets.asset-1.streams.video-1.binding.kind",
        ),
        (
            frame_rate_project,
            "assets.asset-1.streams.video-1.frame_rate_mode",
        ),
        (
            conform_project,
            (
                "timelines.timeline-1.tracks.video-track.items.video-clip."
                "elements.video-clip-element.conform"
            ),
        ),
    )
    for project, expected_path in cases:
        project.validate()
        correlation = _make_correlation(project)

        result = _admit_program_evaluation(
            project,
            correlation=correlation,
            query=FullProgramQuery(),
        )

        assert isinstance(result, ProgramEvaluationUnknown)
        assert tuple(issue.code for issue in result.issues) == (
            ProgramUnknownCode.UNRECOGNIZED_CORE_ENUM,
        )
        assert result.issues[0].path == expected_path


@pytest.mark.parametrize(
    ("enum_type", "known_members"),
    (
        (TrackKind, _V0_1_TRACK_KINDS),
        (StreamKind, _V0_1_STREAM_KINDS),
        (VideoFrameRateMode, _V0_1_VIDEO_FRAME_RATE_MODES),
        (ConformPolicy, _V0_1_CONFORM_POLICIES),
    ),
)
def test_all_v0_1_core_enum_whitelists_accept_only_explicit_members(
    enum_type: type[object],
    known_members: tuple[object, ...],
) -> None:
    for member in known_members:
        issues = []
        _append_unknown_enum(
            issues,
            value=member,
            expected_type=enum_type,
            known_members=known_members,
            path="test.enum",
            entity_id="known-enum",
        )
        assert issues == []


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

    left_result = program.evaluate_full_program(
        left,
        correlation=_make_correlation(left),
    )
    right_result = program.evaluate_full_program(
        right,
        correlation=_make_correlation(right),
    )

    assert isinstance(left_result, program.ProgramEvaluationSuccess)
    assert isinstance(right_result, program.ProgramEvaluationSuccess)
    left_contributions = left_result.semantics.segments[0].audio_contributions
    right_contributions = right_result.semantics.segments[0].audio_contributions
    assert tuple(value.clip_id for value in left_contributions) == discovery_order
    assert tuple(value.clip_id for value in right_contributions) == tuple(
        reversed(discovery_order)
    )
