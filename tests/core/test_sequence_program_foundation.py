from dataclasses import FrozenInstanceError, fields
from fractions import Fraction

import pytest

import movix.core as core
from movix.core import CoreError, ErrorCode, FrameRate
from movix.core._sequence_program import (
    ProgramCanvas,
    ProgramSettings,
    Sequence,
    SequenceProgramModel,
)


def make_settings() -> ProgramSettings:
    return ProgramSettings(
        edit_rate=FrameRate(30_000, 1_001),
        canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def make_sequence(
    *,
    sequence_id: str = "sequence-1",
    timeline_id: str = "timeline-1",
) -> Sequence:
    return Sequence(
        id=sequence_id,
        name="Program",
        timeline_id=timeline_id,
        program_settings=make_settings(),
    )


def assert_reason(error: CoreError, code: ErrorCode, reason: str) -> None:
    assert error.code == code
    assert error.details["reason"] == reason


def make_non_sequence_collection(kind: str, value: object) -> object:
    if kind == "set":
        return {value}
    if kind == "mapping":
        return {value: True}
    if kind == "generator":
        return (item for item in (value,))
    raise AssertionError(f"unknown collection kind: {kind}")


def test_program_canvas_is_exact_frozen_slotted_value() -> None:
    canvas = ProgramCanvas(1_920, 1_080, Fraction(2, 2))

    assert canvas == ProgramCanvas(1_920, 1_080, Fraction(1, 1))
    assert tuple(field.name for field in fields(ProgramCanvas)) == (
        "width_pixels",
        "height_pixels",
        "pixel_aspect_ratio",
    )
    assert not hasattr(canvas, "__dict__")
    with pytest.raises(FrozenInstanceError):
        canvas.width_pixels = 720  # type: ignore[misc]


@pytest.mark.parametrize(
    ("width", "height"),
    (
        (True, 1_080),
        (1_920, False),
        (0, 1_080),
        (1_920, 0),
        (-1, 1_080),
        (1_920, -1),
        (1.0, 1_080),
        (1_920, "1080"),
    ),
)
def test_program_canvas_rejects_non_positive_or_non_integer_dimensions(
    width: object,
    height: object,
) -> None:
    with pytest.raises(CoreError) as raised:
        ProgramCanvas(width, height, Fraction(1, 1))  # type: ignore[arg-type]

    assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "invalid_program_canvas",
    )


@pytest.mark.parametrize(
    "pixel_aspect_ratio",
    (1.0, 1, Fraction(0, 1), Fraction(-1, 1)),
)
def test_program_canvas_rejects_float_non_fraction_and_non_positive_par(
    pixel_aspect_ratio: object,
) -> None:
    with pytest.raises(CoreError) as raised:
        ProgramCanvas(1_920, 1_080, pixel_aspect_ratio)  # type: ignore[arg-type]

    assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "invalid_program_canvas",
    )


def test_program_settings_has_only_edit_rate_and_canvas_owners() -> None:
    settings = make_settings()

    assert tuple(field.name for field in fields(ProgramSettings)) == (
        "edit_rate",
        "canvas",
    )
    assert settings.edit_rate == FrameRate(30_000, 1_001)
    assert settings.canvas == ProgramCanvas(1_920, 1_080, Fraction(1, 1))
    assert not hasattr(settings, "__dict__")
    with pytest.raises(FrozenInstanceError):
        settings.canvas = ProgramCanvas(720, 1_280, Fraction(1, 1))  # type: ignore[misc]


@pytest.mark.parametrize(
    ("edit_rate", "canvas", "code"),
    (
        (30, ProgramCanvas(1_920, 1_080, Fraction(1, 1)), ErrorCode.INVALID_TIME),
        (FrameRate(30, 1), None, ErrorCode.INVALID_PROJECT),
    ),
)
def test_program_settings_rejects_imprecise_field_types(
    edit_rate: object,
    canvas: object,
    code: ErrorCode,
) -> None:
    with pytest.raises(CoreError) as raised:
        ProgramSettings(edit_rate=edit_rate, canvas=canvas)  # type: ignore[arg-type]

    assert_reason(raised.value, code, "invalid_program_settings")


def test_sequence_preserves_exact_identity_name_graph_and_settings() -> None:
    settings = make_settings()
    sequence = Sequence(
        id="sequence-1",
        name="",
        timeline_id="timeline-1",
        program_settings=settings,
    )

    assert sequence == Sequence(
        id="sequence-1",
        name="",
        timeline_id="timeline-1",
        program_settings=settings,
    )
    assert tuple(field.name for field in fields(Sequence)) == (
        "id",
        "name",
        "timeline_id",
        "program_settings",
        "markers",
        "main_video_track_id",
    )
    assert sequence.main_video_track_id is None
    assert sequence.markers == ()
    assert not hasattr(sequence, "__dict__")
    with pytest.raises(FrozenInstanceError):
        sequence.name = "Renamed"  # type: ignore[misc]


@pytest.mark.parametrize(
    ("sequence_id", "name", "timeline_id", "expected_code", "reason"),
    (
        ("", "Program", "timeline-1", ErrorCode.INVALID_ID, None),
        ("sequence-1", 1, "timeline-1", ErrorCode.INVALID_PROJECT, "invalid_sequence"),
        ("sequence-1", "Program", "  ", ErrorCode.INVALID_ID, None),
    ),
)
def test_sequence_reuses_existing_identity_and_name_validation(
    sequence_id: object,
    name: object,
    timeline_id: object,
    expected_code: ErrorCode,
    reason: str | None,
) -> None:
    with pytest.raises(CoreError) as raised:
        Sequence(
            id=sequence_id,  # type: ignore[arg-type]
            name=name,  # type: ignore[arg-type]
            timeline_id=timeline_id,  # type: ignore[arg-type]
            program_settings=make_settings(),
        )

    assert raised.value.code == expected_code
    if reason is not None:
        assert raised.value.details["reason"] == reason


def test_sequence_requires_program_settings_value() -> None:
    with pytest.raises(CoreError) as raised:
        Sequence(
            id="sequence-1",
            name="Program",
            timeline_id="timeline-1",
            program_settings=None,  # type: ignore[arg-type]
        )

    assert_reason(raised.value, ErrorCode.INVALID_PROJECT, "invalid_sequence")


def test_target_model_accepts_exactly_one_sequence_with_existing_graph() -> None:
    model = SequenceProgramModel(
        sequences=(make_sequence(),),
        timeline_graph_ids=("timeline-1",),
    )

    assert model.sequences == (make_sequence(),)
    assert model.timeline_graph_ids == ("timeline-1",)
    assert not hasattr(model, "__dict__")
    with pytest.raises(FrozenInstanceError):
        model.sequences = ()  # type: ignore[misc]


@pytest.mark.parametrize("container_type", (list, tuple))
def test_target_model_accepts_explicit_ordered_sequence_inputs(
    container_type: type[list[object]] | type[tuple[object, ...]],
) -> None:
    sequence = make_sequence()
    model = SequenceProgramModel(
        sequences=container_type((sequence,)),  # type: ignore[arg-type]
        timeline_graph_ids=container_type(("timeline-1",)),  # type: ignore[arg-type]
    )

    assert model.sequences == (sequence,)
    assert model.timeline_graph_ids == ("timeline-1",)


@pytest.mark.parametrize("boundary", ("sequences", "timeline_graph_ids"))
@pytest.mark.parametrize("collection_kind", ("set", "mapping", "generator"))
def test_target_model_rejects_non_sequence_collection_inputs(
    boundary: str,
    collection_kind: str,
) -> None:
    values: dict[str, object] = {
        "sequences": (make_sequence(),),
        "timeline_graph_ids": ("timeline-1",),
    }
    item = make_sequence() if boundary == "sequences" else "timeline-1"
    values[boundary] = make_non_sequence_collection(collection_kind, item)

    with pytest.raises(CoreError) as raised:
        SequenceProgramModel(
            sequences=values["sequences"],  # type: ignore[arg-type]
            timeline_graph_ids=values["timeline_graph_ids"],  # type: ignore[arg-type]
        )

    assert_reason(raised.value, ErrorCode.INVALID_PROJECT, "invalid_sequence")
    assert raised.value.path == boundary


def test_target_model_rejects_zero_sequences() -> None:
    with pytest.raises(CoreError) as raised:
        SequenceProgramModel(
            sequences=(),
            timeline_graph_ids=("timeline-1",),
        )

    assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "sequence_count_mismatch",
    )


def test_target_model_rejects_multiple_sequences() -> None:
    with pytest.raises(CoreError) as raised:
        SequenceProgramModel(
            sequences=(
                make_sequence(sequence_id="sequence-1"),
                make_sequence(sequence_id="sequence-2"),
            ),
            timeline_graph_ids=("timeline-1",),
        )

    assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "graph_owner_conflict",
    )


@pytest.mark.parametrize("graph_ids", ((), ("timeline-1", "timeline-2")))
def test_target_model_requires_exactly_one_graph(
    graph_ids: tuple[str, ...],
) -> None:
    with pytest.raises(CoreError) as raised:
        SequenceProgramModel(
            sequences=(make_sequence(),),
            timeline_graph_ids=graph_ids,
        )

    assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "sequence_graph_count_mismatch",
    )


def test_target_model_rejects_missing_graph() -> None:
    with pytest.raises(CoreError) as raised:
        SequenceProgramModel(
            sequences=(make_sequence(timeline_id="missing"),),
            timeline_graph_ids=("timeline-1",),
        )

    assert_reason(
        raised.value,
        ErrorCode.ENTITY_NOT_FOUND,
        "sequence_graph_missing",
    )


def test_target_model_reports_explicit_graph_owner_conflict() -> None:
    with pytest.raises(CoreError) as raised:
        SequenceProgramModel(
            sequences=(
                make_sequence(sequence_id="sequence-1"),
                make_sequence(sequence_id="sequence-2"),
            ),
            timeline_graph_ids=("timeline-1",),
        )

    assert_reason(
        raised.value,
        ErrorCode.INVALID_PROJECT,
        "graph_owner_conflict",
    )
    assert raised.value.details["first_sequence_id"] == "sequence-1"
    assert raised.value.details["conflicting_sequence_id"] == "sequence-2"


def test_cutover_exposes_only_the_accepted_sequence_program_surface() -> None:
    assert len(core.__all__) == 68
    assert len(core.__all__) == len(set(core.__all__))
    for name in (
        "LegacyV02SequenceProgramCandidate",
        "OpaqueLegacyMediaTarget",
        "PROJECT_JSON_LEGACY_SCHEMAS",
        "PROJECT_JSON_SUPPORTED_SCHEMAS",
        "ProjectMigrationError",
        "ProjectMigrationErrorCode",
        "ProjectMigrationIntent",
        "ProjectMigrationKind",
        "ProjectMigrationMode",
        "ProjectMigrationResult",
        "SequenceProgramModel",
        "decode_legacy_media_locator",
        "materialize_legacy_v02_sequence_program_candidate",
        "migrate_legacy_project",
    ):
        assert name not in core.__all__
        assert not hasattr(core, name)
    for name in ("ProgramCanvas", "ProgramSettings", "Sequence"):
        assert name in core.__all__
        assert hasattr(core, name)
