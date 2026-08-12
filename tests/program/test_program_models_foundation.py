import hashlib
from dataclasses import FrozenInstanceError, fields
from fractions import Fraction
from typing import get_args

import pytest

import movix.program as program
from movix.core import (
    ConformPolicy,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProjectSemanticSnapshot,
    StreamKind,
    Time,
    TimeRange,
    VideoDisplayTransform,
    VideoFrameRateMode,
)
from movix.program.models import (
    PROGRAM_SEMANTICS_VERSION,
    FullProgramQuery,
    ProgramAlignment,
    ProgramAudioKind,
    ProgramBackground,
    ProgramCanvasIntent,
    ProgramCapabilityKind,
    ProgramCapabilityRequirement,
    ProgramContentKind,
    ProgramEvaluationIssue,
    ProgramEvaluationMode,
    ProgramEvaluationQuery,
    ProgramEvaluationStatus,
    ProgramFitMode,
    ProgramHeader,
    ProgramInputCorrelation,
    ProgramInvalidCode,
    ProgramMediaRevisionConstraint,
    ProgramRangeRequest,
    ProgramResourceFact,
    ProgramSilenceReason,
    ProgramSourceDependency,
    ProgramSourceKey,
    ProgramTimeQuery,
    ProgramTimeState,
    ProgramUnknownCode,
    ProgramUnsupportedCode,
)


VIDEO_SOURCE = ProgramSourceKey("asset-video", "video-1", StreamKind.VIDEO)
AUDIO_SOURCE = ProgramSourceKey("asset-video", "audio-1", StreamKind.AUDIO)
VIDEO_TARGET = LocalSemanticMediaTarget(
    MediaPathFlavor.POSIX,
    "/program/media/camera.mov",
)
VIDEO_FACTS = (
    ProgramResourceFact.MEDIA_BYTES,
    ProgramResourceFact.EXACT_STREAM_BINDING,
    ProgramResourceFact.STABLE_MEDIA_REVISION,
    ProgramResourceFact.VIDEO_PRESENTATION_TIMING,
    ProgramResourceFact.VIDEO_CODED_RASTER,
    ProgramResourceFact.VIDEO_PIXEL_ASPECT_RATIO,
)
AUDIO_FACTS = (
    ProgramResourceFact.MEDIA_BYTES,
    ProgramResourceFact.EXACT_STREAM_BINDING,
    ProgramResourceFact.STABLE_MEDIA_REVISION,
    ProgramResourceFact.AUDIO_PRESENTATION_TIMING,
)


def make_snapshot(payload: bytes = b"{}") -> ProjectSemanticSnapshot:
    return ProjectSemanticSnapshot(
        schema="movix.project.v0.3",
        normalized_bytes=payload,
        sha256=hashlib.sha256(payload).hexdigest(),
    )


def make_correlation(**overrides: object) -> ProgramInputCorrelation:
    values: dict[str, object] = {
        "session_id": "session-1",
        "project_id": "project-1",
        "sequence_id": "sequence-1",
        "graph_id": "timeline-1",
        "project_revision": 0,
        "project_snapshot": make_snapshot(),
    }
    values.update(overrides)
    return ProgramInputCorrelation(**values)  # type: ignore[arg-type]


def make_canvas_intent(**overrides: object) -> ProgramCanvasIntent:
    values: dict[str, object] = {
        "canvas": ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        "fit_mode": ProgramFitMode.FIT,
        "alignment": ProgramAlignment.CENTER,
        "background": ProgramBackground.BLACK,
        "crop": False,
        "stretch": False,
    }
    values.update(overrides)
    return ProgramCanvasIntent(**values)  # type: ignore[arg-type]


def make_header(**overrides: object) -> ProgramHeader:
    values: dict[str, object] = {
        "semantics_version": PROGRAM_SEMANTICS_VERSION,
        "program_start": Time.zero(),
        "content_end": Time.seconds(10),
        "eos": Time.seconds(10),
        "edit_rate": FrameRate(30_000, 1_001),
        "canvas_intent": make_canvas_intent(),
    }
    values.update(overrides)
    return ProgramHeader(**values)  # type: ignore[arg-type]


def make_video_dependency(**overrides: object) -> ProgramSourceDependency:
    values: dict[str, object] = {
        "source": VIDEO_SOURCE,
        "semantic_media_target": VIDEO_TARGET,
        "binding": ContainerStreamBinding(2, StreamKind.VIDEO, 10),
        "presentation_offset": Time.seconds(1),
        "declared_duration": Time.seconds(20),
        "frame_rate_mode": VideoFrameRateMode.CONSTANT,
        "frame_rate": FrameRate(24, 1),
        "declared_sample_rate": None,
        "display_transform": VideoDisplayTransform(90, True),
        "media_revision_constraint": (
            ProgramMediaRevisionConstraint.MATCH_EXPECTED_MEDIA_BASELINE
        ),
        "required_facts": VIDEO_FACTS,
    }
    values.update(overrides)
    return ProgramSourceDependency(**values)  # type: ignore[arg-type]


def make_audio_dependency(**overrides: object) -> ProgramSourceDependency:
    values: dict[str, object] = {
        "source": AUDIO_SOURCE,
        "semantic_media_target": VIDEO_TARGET,
        "binding": ContainerStreamBinding(3, StreamKind.AUDIO, 11),
        "presentation_offset": Time.zero(),
        "declared_duration": None,
        "frame_rate_mode": None,
        "frame_rate": None,
        "declared_sample_rate": 48_000,
        "display_transform": None,
        "media_revision_constraint": (
            ProgramMediaRevisionConstraint.MATCH_EXPECTED_MEDIA_BASELINE
        ),
        "required_facts": AUDIO_FACTS,
    }
    values.update(overrides)
    return ProgramSourceDependency(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("enum_type", "expected"),
    (
        (ProgramEvaluationMode, ("full", "time", "range")),
        (
            ProgramEvaluationStatus,
            ("success", "invalid", "unsupported", "unknown"),
        ),
        (
            ProgramTimeState,
            ("empty", "gap", "content", "eos", "after_eos"),
        ),
        (
            ProgramContentKind,
            ("gap", "video_only", "audio_only", "video_audio"),
        ),
        (
            ProgramAudioKind,
            ("linked_original", "canonical_silence"),
        ),
        (
            ProgramSilenceReason,
            ("program_gap", "visible_video_unlinked", "video_only_asset"),
        ),
        (ProgramFitMode, ("fit",)),
        (ProgramAlignment, ("center",)),
        (ProgramBackground, ("black",)),
        (
            ProgramResourceFact,
            (
                "media_bytes",
                "exact_stream_binding",
                "stable_media_revision",
                "video_presentation_timing",
                "video_coded_raster",
                "video_pixel_aspect_ratio",
                "audio_presentation_timing",
            ),
        ),
        (
            ProgramMediaRevisionConstraint,
            ("match_expected_media_baseline",),
        ),
        (
            ProgramCapabilityKind,
            (
                "video_decode_exact_stream",
                "video_sample_conform",
                "video_display_transform",
                "video_canvas_fit",
                "black_canvas_background",
                "video_hard_cut",
                "audio_decode_exact_stream",
                "linked_audio_time_mapping",
                "canonical_silence",
            ),
        ),
        (
            ProgramInvalidCode,
            (
                "invalid_project_type",
                "core_graph_invalid",
                "project_snapshot_mismatch",
                "project_id_mismatch",
                "sequence_id_mismatch",
                "graph_id_mismatch",
                "negative_time",
                "range_empty",
                "range_reversed",
                "range_starts_at_or_after_eos",
                "range_crosses_eos",
            ),
        ),
        (
            ProgramUnsupportedCode,
            ("audio_only_program", "independent_audio_clip", "text_clip"),
        ),
        (
            ProgramUnknownCode,
            (
                "unrecognized_core_object",
                "unrecognized_core_enum",
                "required_semantic_fact_missing",
            ),
        ),
    ),
)
def test_closed_enum_wire_values(enum_type: type, expected: tuple[str, ...]) -> None:
    assert tuple(member.value for member in enum_type) == expected
    assert all(isinstance(member, str) for member in enum_type)


def test_semantics_version_is_fixed() -> None:
    assert PROGRAM_SEMANTICS_VERSION == "movix.program_semantic_evaluation.v0.1"


def test_package_root_publishes_foundation_models() -> None:
    for name in (
        "PROGRAM_SEMANTICS_VERSION",
        "ProgramInputCorrelation",
        "ProgramHeader",
        "ProgramEvaluationIssue",
    ):
        assert name in program.__all__
        assert getattr(program, name) is globals()[name]


def test_foundation_dataclass_fields_match_contract() -> None:
    expected = {
        ProgramInputCorrelation: (
            "session_id",
            "project_id",
            "sequence_id",
            "graph_id",
            "project_revision",
            "project_snapshot",
        ),
        FullProgramQuery: ("mode",),
        ProgramTimeQuery: ("at", "mode"),
        ProgramRangeRequest: ("start", "duration", "mode"),
        ProgramCanvasIntent: (
            "canvas",
            "fit_mode",
            "alignment",
            "background",
            "crop",
            "stretch",
        ),
        ProgramHeader: (
            "semantics_version",
            "program_start",
            "content_end",
            "eos",
            "edit_rate",
            "canvas_intent",
        ),
        ProgramSourceKey: ("asset_id", "stream_id", "kind"),
        ProgramSourceDependency: (
            "source",
            "semantic_media_target",
            "binding",
            "presentation_offset",
            "declared_duration",
            "frame_rate_mode",
            "frame_rate",
            "declared_sample_rate",
            "display_transform",
            "media_revision_constraint",
            "required_facts",
        ),
        ProgramCapabilityRequirement: (
            "kind",
            "source",
            "link_id",
            "conform",
            "display_transform",
        ),
        ProgramEvaluationIssue: (
            "code",
            "path",
            "entity_id",
            "at",
            "time_range",
            "expected_id",
            "actual_id",
            "detected_content_kind",
            "related_entity_ids",
        ),
    }

    for model_type, field_names in expected.items():
        assert tuple(value.name for value in fields(model_type)) == field_names


def test_foundation_dataclasses_are_frozen_and_slotted() -> None:
    instances = (
        make_correlation(),
        FullProgramQuery(),
        ProgramTimeQuery(Time.zero()),
        ProgramRangeRequest(Time.zero(), Time.seconds(1)),
        make_canvas_intent(),
        make_header(),
        VIDEO_SOURCE,
        make_video_dependency(),
        ProgramCapabilityRequirement(
            ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
            source=VIDEO_SOURCE,
        ),
        ProgramEvaluationIssue(
            ProgramInvalidCode.INVALID_PROJECT_TYPE,
            path="project",
        ),
    )

    for instance in instances:
        assert not hasattr(instance, "__dict__")
        first_field = fields(instance)[0].name
        with pytest.raises(FrozenInstanceError):
            setattr(instance, first_field, getattr(instance, first_field))

    dependency = make_video_dependency()
    assert hash(dependency) == hash(make_video_dependency())
    assert not hasattr(dependency, "uri")


@pytest.mark.parametrize(
    "overrides",
    (
        {"session_id": ""},
        {"project_id": "  "},
        {"sequence_id": 1},
        {"graph_id": None},
        {"project_revision": True},
        {"project_revision": -1},
        {"project_revision": 1.0},
        {"project_snapshot": "digest-only"},
    ),
)
def test_correlation_rejects_invalid_identity_revision_or_snapshot(
    overrides: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        make_correlation(**overrides)


def test_correlation_preserves_complete_snapshot_value() -> None:
    snapshot = make_snapshot(b'{"project":"exact"}')
    correlation = make_correlation(project_revision=9, project_snapshot=snapshot)

    assert correlation.project_revision == 9
    assert correlation.project_snapshot is snapshot
    assert correlation.project_snapshot.schema == "movix.project.v0.3"
    assert correlation.project_snapshot.normalized_bytes == b'{"project":"exact"}'
    assert correlation.project_snapshot.sha256 == hashlib.sha256(
        b'{"project":"exact"}'
    ).hexdigest()


def test_queries_fix_mode_and_admit_invalid_time_values_for_evaluator() -> None:
    assert FullProgramQuery().mode is ProgramEvaluationMode.FULL
    assert ProgramTimeQuery(Time.seconds(-1)).mode is ProgramEvaluationMode.TIME

    zero = ProgramRangeRequest(Time.seconds(-1), Time.zero())
    reversed_request = ProgramRangeRequest(Time.zero(), Time.seconds(-1))
    assert zero.mode is ProgramEvaluationMode.RANGE
    assert zero.start == Time.seconds(-1)
    assert zero.duration == Time.zero()
    assert reversed_request.duration == Time.seconds(-1)

    with pytest.raises(TypeError):
        FullProgramQuery(mode=ProgramEvaluationMode.TIME)  # type: ignore[call-arg]


def test_query_alias_and_mode_fields_are_closed() -> None:
    assert get_args(ProgramEvaluationQuery) == (
        FullProgramQuery,
        ProgramTimeQuery,
        ProgramRangeRequest,
    )
    for query_type in (FullProgramQuery, ProgramTimeQuery, ProgramRangeRequest):
        assert fields(query_type)[-1].name == "mode"
        assert fields(query_type)[-1].init is False


@pytest.mark.parametrize(
    ("constructor", "arguments"),
    (
        (ProgramTimeQuery, (0,)),
        (ProgramRangeRequest, (Time.zero(), 0)),
        (ProgramRangeRequest, (0, Time.zero())),
    ),
)
def test_queries_require_core_time_values(
    constructor: type,
    arguments: tuple[object, ...],
) -> None:
    with pytest.raises(TypeError):
        constructor(*arguments)


def test_canvas_intent_accepts_only_v01_closed_combination() -> None:
    intent = make_canvas_intent()

    assert intent.canvas == ProgramCanvas(1_920, 1_080, Fraction(1, 1))
    assert intent.fit_mode is ProgramFitMode.FIT
    assert intent.alignment is ProgramAlignment.CENTER
    assert intent.background is ProgramBackground.BLACK
    assert intent.crop is False
    assert intent.stretch is False


@pytest.mark.parametrize(
    "overrides",
    (
        {"canvas": None},
        {"fit_mode": "fit"},
        {"alignment": "center"},
        {"background": "black"},
        {"crop": 0},
        {"stretch": 0},
        {"crop": True},
        {"stretch": True},
    ),
)
def test_canvas_intent_rejects_non_closed_or_imprecise_values(
    overrides: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        make_canvas_intent(**overrides)


def test_header_preserves_exact_program_boundaries() -> None:
    header = make_header()

    assert header.semantics_version == PROGRAM_SEMANTICS_VERSION
    assert header.program_start == Time.zero()
    assert header.content_end == header.eos == Time.seconds(10)
    assert header.edit_rate == FrameRate(30_000, 1_001)


@pytest.mark.parametrize(
    "overrides",
    (
        {"semantics_version": "movix.program_semantic_evaluation.v0.2"},
        {"semantics_version": 1},
        {"program_start": Time.seconds(1)},
        {"program_start": 0},
        {"content_end": Time.seconds(-1), "eos": Time.seconds(-1)},
        {"content_end": Time.seconds(9)},
        {"eos": 10},
        {"edit_rate": 30},
        {"canvas_intent": None},
    ),
)
def test_header_rejects_invalid_types_version_or_boundaries(
    overrides: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        make_header(**overrides)


@pytest.mark.parametrize(
    "arguments",
    (
        ("", "video-1", StreamKind.VIDEO),
        ("asset-1", "  ", StreamKind.VIDEO),
        (1, "video-1", StreamKind.VIDEO),
        ("asset-1", "video-1", "video"),
    ),
)
def test_source_key_requires_exact_core_identity_and_kind(
    arguments: tuple[object, object, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        ProgramSourceKey(*arguments)  # type: ignore[arg-type]


def test_video_dependency_preserves_core_values_and_canonicalizes_facts() -> None:
    dependency = make_video_dependency(
        required_facts=tuple(reversed(VIDEO_FACTS)) + VIDEO_FACTS[:1]
    )

    assert dependency.source is VIDEO_SOURCE
    assert dependency.semantic_media_target is VIDEO_TARGET
    assert dependency.binding == ContainerStreamBinding(2, StreamKind.VIDEO, 10)
    assert dependency.presentation_offset == Time.seconds(1)
    assert dependency.declared_duration == Time.seconds(20)
    assert dependency.frame_rate_mode is VideoFrameRateMode.CONSTANT
    assert dependency.frame_rate == FrameRate(24, 1)
    assert dependency.declared_sample_rate is None
    assert dependency.display_transform == VideoDisplayTransform(90, True)
    assert dependency.required_facts == VIDEO_FACTS


def test_video_dependency_accepts_unobserved_binding_and_nonconstant_cadence() -> None:
    dependency = make_video_dependency(
        binding=None,
        frame_rate_mode=VideoFrameRateMode.UNKNOWN,
        frame_rate=None,
    )

    assert dependency.binding is None
    assert dependency.frame_rate_mode is VideoFrameRateMode.UNKNOWN
    assert dependency.frame_rate is None


def test_audio_dependency_preserves_core_values_and_canonicalizes_facts() -> None:
    dependency = make_audio_dependency(
        required_facts=tuple(reversed(AUDIO_FACTS)) + AUDIO_FACTS[-1:]
    )

    assert dependency.source is AUDIO_SOURCE
    assert dependency.frame_rate_mode is None
    assert dependency.frame_rate is None
    assert dependency.declared_sample_rate == 48_000
    assert dependency.display_transform is None
    assert dependency.required_facts == AUDIO_FACTS


@pytest.mark.parametrize(
    "overrides",
    (
        {"source": None},
        {"semantic_media_target": "media/camera.mov"},
        {"semantic_media_target": 1},
        {"uri": "media/camera.mov"},
        {"binding": ContainerStreamBinding(0, StreamKind.AUDIO)},
        {"presentation_offset": Time.seconds(-1)},
        {"presentation_offset": 0},
        {"declared_duration": Time.zero()},
        {"declared_duration": Time.seconds(-1)},
        {"declared_duration": 1},
        {"frame_rate_mode": None},
        {"frame_rate_mode": "constant"},
        {"frame_rate": None},
        {
            "frame_rate_mode": VideoFrameRateMode.UNKNOWN,
            "frame_rate": FrameRate(24, 1),
        },
        {"declared_sample_rate": 48_000},
        {"display_transform": None},
        {"display_transform": "identity"},
        {"media_revision_constraint": "future_revision_constraint"},
        {"required_facts": VIDEO_FACTS[:-1]},
        {"required_facts": list(VIDEO_FACTS)},
    ),
)
def test_video_dependency_rejects_invalid_field_matrix(
    overrides: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        make_video_dependency(**overrides)


@pytest.mark.parametrize(
    "overrides",
    (
        {"binding": ContainerStreamBinding(0, StreamKind.VIDEO)},
        {"frame_rate_mode": VideoFrameRateMode.UNKNOWN},
        {"frame_rate": FrameRate(24, 1)},
        {"display_transform": VideoDisplayTransform()},
        {"declared_sample_rate": True},
        {"declared_sample_rate": 0},
        {"declared_sample_rate": 48_000.0},
        {"required_facts": AUDIO_FACTS[:-1]},
        {"required_facts": AUDIO_FACTS + (ProgramResourceFact.VIDEO_CODED_RASTER,)},
    ),
)
def test_audio_dependency_rejects_invalid_field_matrix(
    overrides: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        make_audio_dependency(**overrides)


@pytest.mark.parametrize(
    "requirement",
    (
        ProgramCapabilityRequirement(
            ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
            source=VIDEO_SOURCE,
        ),
        ProgramCapabilityRequirement(
            ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM,
            source=VIDEO_SOURCE,
            conform=ConformPolicy.NEAREST_FRAME,
        ),
        ProgramCapabilityRequirement(
            ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM,
            source=VIDEO_SOURCE,
            display_transform=VideoDisplayTransform(180, False),
        ),
        ProgramCapabilityRequirement(
            ProgramCapabilityKind.VIDEO_CANVAS_FIT,
            source=VIDEO_SOURCE,
        ),
        ProgramCapabilityRequirement(
            ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND,
        ),
        ProgramCapabilityRequirement(ProgramCapabilityKind.VIDEO_HARD_CUT),
        ProgramCapabilityRequirement(
            ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM,
            source=AUDIO_SOURCE,
        ),
        ProgramCapabilityRequirement(
            ProgramCapabilityKind.LINKED_AUDIO_TIME_MAPPING,
            source=AUDIO_SOURCE,
            link_id="link-1",
        ),
        ProgramCapabilityRequirement(ProgramCapabilityKind.CANONICAL_SILENCE),
    ),
)
def test_capability_requirement_accepts_each_closed_parameter_row(
    requirement: ProgramCapabilityRequirement,
) -> None:
    assert isinstance(requirement.kind, ProgramCapabilityKind)


@pytest.mark.parametrize(
    "arguments",
    (
        {"kind": "video_decode_exact_stream", "source": VIDEO_SOURCE},
        {"kind": ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM},
        {
            "kind": ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
            "source": AUDIO_SOURCE,
        },
        {
            "kind": ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
            "source": VIDEO_SOURCE,
            "link_id": "link-1",
        },
        {
            "kind": ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM,
            "source": VIDEO_SOURCE,
        },
        {
            "kind": ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM,
            "source": VIDEO_SOURCE,
            "conform": "none",
        },
        {
            "kind": ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM,
            "source": VIDEO_SOURCE,
        },
        {
            "kind": ProgramCapabilityKind.VIDEO_CANVAS_FIT,
            "source": AUDIO_SOURCE,
        },
        {
            "kind": ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND,
            "source": VIDEO_SOURCE,
        },
        {
            "kind": ProgramCapabilityKind.VIDEO_HARD_CUT,
            "conform": ConformPolicy.NONE,
        },
        {
            "kind": ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM,
            "source": VIDEO_SOURCE,
        },
        {
            "kind": ProgramCapabilityKind.LINKED_AUDIO_TIME_MAPPING,
            "source": AUDIO_SOURCE,
        },
        {
            "kind": ProgramCapabilityKind.LINKED_AUDIO_TIME_MAPPING,
            "source": VIDEO_SOURCE,
            "link_id": "link-1",
        },
        {
            "kind": ProgramCapabilityKind.LINKED_AUDIO_TIME_MAPPING,
            "source": AUDIO_SOURCE,
            "link_id": "",
        },
        {
            "kind": ProgramCapabilityKind.CANONICAL_SILENCE,
            "display_transform": VideoDisplayTransform(),
        },
    ),
)
def test_capability_requirement_rejects_other_parameter_combinations(
    arguments: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        ProgramCapabilityRequirement(**arguments)  # type: ignore[arg-type]


def test_issue_accepts_each_code_family_and_canonicalizes_related_ids() -> None:
    identity = ProgramEvaluationIssue(
        ProgramInvalidCode.PROJECT_ID_MISMATCH,
        path="project.id",
        expected_id="project-expected",
        actual_id="project-actual",
    )
    graph = ProgramEvaluationIssue(
        ProgramInvalidCode.CORE_GRAPH_INVALID,
        path="timeline.tracks",
        entity_id="timeline-1",
        related_entity_ids=("clip-2", "clip-1", "clip-2"),
    )
    time_issue = ProgramEvaluationIssue(
        ProgramInvalidCode.RANGE_CROSSES_EOS,
        path="query.range",
        at=Time.seconds(10),
        time_range=TimeRange(Time.seconds(9), Time.seconds(2)),
    )
    unsupported = ProgramEvaluationIssue(
        ProgramUnsupportedCode.AUDIO_ONLY_PROGRAM,
        path="timeline",
        entity_id="audio-clip-1",
        detected_content_kind=ProgramContentKind.AUDIO_ONLY,
        related_entity_ids=("audio-clip-2", "audio-clip-1"),
    )
    unknown = ProgramEvaluationIssue(
        ProgramUnknownCode.UNRECOGNIZED_CORE_OBJECT,
        path="timeline.tracks[0].items[0]",
        entity_id="future-1",
        related_entity_ids=("owner-1",),
    )

    assert identity.expected_id == "project-expected"
    assert identity.actual_id == "project-actual"
    assert graph.related_entity_ids == ("clip-1", "clip-2")
    assert time_issue.time_range == TimeRange(Time.seconds(9), Time.seconds(2))
    assert unsupported.detected_content_kind is ProgramContentKind.AUDIO_ONLY
    assert unknown.entity_id == "future-1"


@pytest.mark.parametrize(
    "arguments",
    (
        {"code": "core_graph_invalid", "path": "timeline"},
        {"code": ProgramInvalidCode.INVALID_PROJECT_TYPE, "path": ""},
        {
            "code": ProgramInvalidCode.INVALID_PROJECT_TYPE,
            "path": "project",
            "entity_id": "project-1",
        },
        {
            "code": ProgramInvalidCode.PROJECT_SNAPSHOT_MISMATCH,
            "path": "correlation.project_snapshot",
            "expected_id": "snapshot-1",
        },
        {
            "code": ProgramInvalidCode.PROJECT_ID_MISMATCH,
            "path": "project.id",
            "entity_id": "project-1",
        },
        {
            "code": ProgramInvalidCode.CORE_GRAPH_INVALID,
            "path": "timeline",
            "at": Time.zero(),
        },
        {
            "code": ProgramInvalidCode.NEGATIVE_TIME,
            "path": "query.at",
            "related_entity_ids": ("timeline-1",),
        },
        {
            "code": ProgramUnsupportedCode.TEXT_CLIP,
            "path": "timeline.items.text-1",
            "expected_id": "text-1",
        },
        {
            "code": ProgramUnknownCode.UNRECOGNIZED_CORE_ENUM,
            "path": "timeline.items.future-1",
            "detected_content_kind": ProgramContentKind.VIDEO_ONLY,
        },
        {
            "code": ProgramInvalidCode.CORE_GRAPH_INVALID,
            "path": "timeline",
            "related_entity_ids": ["clip-1"],
        },
        {
            "code": ProgramInvalidCode.CORE_GRAPH_INVALID,
            "path": "timeline",
            "related_entity_ids": ("",),
        },
        {
            "code": ProgramInvalidCode.RANGE_EMPTY,
            "path": "query.range",
            "at": 0,
        },
        {
            "code": ProgramInvalidCode.RANGE_CROSSES_EOS,
            "path": "query.range",
            "time_range": (Time.zero(), Time.seconds(1)),
        },
    ),
)
def test_issue_rejects_wrong_code_types_or_field_combinations(
    arguments: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        ProgramEvaluationIssue(**arguments)  # type: ignore[arg-type]


def test_issue_has_no_message_details_or_open_payload() -> None:
    with pytest.raises(TypeError):
        ProgramEvaluationIssue(
            ProgramInvalidCode.INVALID_PROJECT_TYPE,
            path="project",
            message="not allowed",  # type: ignore[call-arg]
        )
    with pytest.raises(TypeError):
        ProgramEvaluationIssue(
            ProgramInvalidCode.INVALID_PROJECT_TYPE,
            path="project",
            details={},  # type: ignore[call-arg]
        )
