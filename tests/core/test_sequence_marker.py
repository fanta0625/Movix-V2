from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    CoreError,
    ErrorCode,
    FrameRate,
    MarkerColor,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    ProjectFormatError,
    ProjectFormatErrorCode,
    Sequence,
    SequenceMarker,
    Time,
    create_project_semantic_snapshot,
)
from tests.core.support import make_empty_project, round_trip_project_v04


CONTEXT = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")


def marker(
    marker_id: str,
    *,
    seconds: Fraction = Fraction(1, 1),
    name: str = "Marker",
    color: MarkerColor = MarkerColor.DEFAULT,
) -> SequenceMarker:
    return SequenceMarker(
        id=marker_id,
        time=Time(seconds.numerator, seconds.denominator),
        name=name,
        color=color,
    )


def settings(rate: FrameRate = FrameRate(25, 1)) -> ProgramSettings:
    return ProgramSettings(rate, ProgramCanvas(1_920, 1_080, Fraction(1, 1)))


def test_marker_rejects_invalid_fields() -> None:
    with pytest.raises(CoreError) as raised:
        SequenceMarker(id="", time=Time.zero(), name="A")
    assert raised.value.code == ErrorCode.INVALID_ID

    with pytest.raises(CoreError) as raised:
        SequenceMarker(id="m", time="0", name="A")  # type: ignore[arg-type]
    assert raised.value.code == ErrorCode.INVALID_TIME

    with pytest.raises(CoreError) as raised:
        SequenceMarker(id="m", time=Time(-1, 25), name="A")
    assert raised.value.code == ErrorCode.INVALID_TIME

    for blank in ("", "   "):
        with pytest.raises(CoreError) as raised:
            SequenceMarker(id="m", time=Time.zero(), name=blank)
        assert raised.value.code == ErrorCode.INVALID_PROJECT
        assert raised.value.details["reason"] == "invalid_sequence_marker"

    with pytest.raises(CoreError) as raised:
        SequenceMarker(id="m", time=Time.zero(), name="A", color="red")  # type: ignore[arg-type]
    assert raised.value.code == ErrorCode.INVALID_PROJECT


def test_sequence_normalizes_marker_order_and_rejects_duplicate_ids() -> None:
    sequence = Sequence(
        id="sequence-1",
        name="Program",
        timeline_id="timeline-1",
        program_settings=settings(),
        markers=(marker("m-b", seconds=Fraction(2, 1)), marker("m-a")),
    )
    assert tuple(value.id for value in sequence.markers) == ("m-a", "m-b")

    with pytest.raises(CoreError) as raised:
        Sequence(
            id="sequence-1",
            name="Program",
            timeline_id="timeline-1",
            program_settings=settings(),
            markers=(marker("m"), marker("m", seconds=Fraction(2, 1))),
        )
    assert raised.value.code == ErrorCode.DUPLICATE_ID


def test_sequence_rejects_frame_misaligned_marker() -> None:
    with pytest.raises(CoreError) as raised:
        Sequence(
            id="sequence-1",
            name="Program",
            timeline_id="timeline-1",
            program_settings=settings(FrameRate(25, 1)),
            markers=(marker("m", seconds=Fraction(1, 100)),),
        )
    assert raised.value.code == ErrorCode.FRAME_MISALIGNED
    assert raised.value.details["reason"] == "frame_misaligned"


def test_project_json_round_trips_ordered_markers() -> None:
    project = Project.create(
        name="P",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=settings(),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
        markers=(
            marker("m2", seconds=Fraction(2, 1), name="Two", color=MarkerColor.AMBER),
            marker("m1", seconds=Fraction(1, 1), name="One", color=MarkerColor.RED),
        ),
    )
    document = project.to_dict(target_context=CONTEXT)
    assert document["sequence"]["markers"] == [
        {
            "id": "m1",
            "time": {"value": 1, "timescale": 1},
            "name": "One",
            "color": "red",
        },
        {
            "id": "m2",
            "time": {"value": 2, "timescale": 1},
            "name": "Two",
            "color": "amber",
        },
    ]

    reloaded = round_trip_project_v04(project)
    assert reloaded.sequence.markers == project.sequence.markers
    assert reloaded.to_dict(target_context=CONTEXT) == document


def test_project_json_requires_and_closes_marker_fields() -> None:
    project = make_empty_project(name="P", project_id="project-1")
    document = project.to_dict(target_context=CONTEXT)

    without_markers = {
        **document,
        "sequence": {
            key: value
            for key, value in document["sequence"].items()
            if key != "markers"
        },
    }
    with pytest.raises(ProjectFormatError) as raised:
        Project.from_dict(without_markers, source_context=CONTEXT)
    assert raised.value.code == ProjectFormatErrorCode.MISSING_FIELD

    unknown_marker_field = {
        **document,
        "sequence": {
            **document["sequence"],
            "markers": [
                {
                    "id": "m",
                    "time": {"value": 0, "timescale": 1},
                    "name": "A",
                    "color": "default",
                    "payload": {},
                }
            ],
        },
    }
    with pytest.raises(ProjectFormatError) as raised:
        Project.from_dict(unknown_marker_field, source_context=CONTEXT)
    assert raised.value.code == ProjectFormatErrorCode.UNKNOWN_FIELD

    invalid_color = {
        **document,
        "sequence": {
            **document["sequence"],
            "markers": [
                {
                    "id": "m",
                    "time": {"value": 0, "timescale": 1},
                    "name": "A",
                    "color": "#ff0000",
                }
            ],
        },
    }
    with pytest.raises(ProjectFormatError) as raised:
        Project.from_dict(invalid_color, source_context=CONTEXT)
    assert raised.value.code == ProjectFormatErrorCode.INVALID_FIELD


def test_program_settings_replacement_revalidates_and_preserves_markers() -> None:
    project = Project.create(
        name="P",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=settings(FrameRate(25, 1)),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
        markers=(marker("m", seconds=Fraction(1, 25)),),
    )

    # 1/25s is not aligned to 24fps, so swapping the edit rate must fail
    # without changing the published Project.
    before = project.sequence
    with pytest.raises(CoreError) as raised:
        project._replace_program_settings(settings(FrameRate(24, 1)))
    assert raised.value.code == ErrorCode.FRAME_MISALIGNED
    assert project.sequence is before

    project._replace_program_settings(settings(FrameRate(50, 1)))
    assert project.sequence.markers == (marker("m", seconds=Fraction(1, 25)),)


def test_semantic_snapshot_changes_with_marker_content() -> None:
    base = create_project_semantic_snapshot(
        make_empty_project(name="P", project_id="project-1")
    )
    with_marker = create_project_semantic_snapshot(
        Project.create(
            name="P",
            sequence_name="Program",
            timeline_name="Main",
            program_settings=settings(),
            project_id="project-1",
            sequence_id="sequence-1",
            timeline_id="timeline-1",
            markers=(marker("m"),),
        )
    )
    assert base != with_marker


def test_replace_sequence_markers_is_atomic_on_failure() -> None:
    project = make_empty_project(name="P", project_id="project-1")
    with pytest.raises(CoreError):
        project._replace_sequence_markers((marker("m", seconds=Fraction(1, 100)),))
    assert project.sequence.markers == ()
