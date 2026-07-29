from copy import deepcopy
from fractions import Fraction

import pytest

import movix.core as core
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
)
from movix.core._project_json_v03 import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    _target_project_pretty_bytes,
    target_project_from_dict,
)
from movix.core._sequence_program import ProgramCanvas, ProgramSettings, Sequence
from movix.core._target_project import _TargetProject
from movix.core._target_timeline import _TargetTimeline


def make_rich_target_project() -> _TargetProject:
    project = _TargetProject.create(
        name="Rich target",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(30_000, 1_001),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-rich",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
        metadata={"movix.project": {"z": 2, "a": [1, {"b": True}]}},
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        uri="media/camera.mov",
        streams=(
            VideoStream(
                id="video-1",
                duration=Time.seconds(20),
                frame_rate=FrameRate(30_000, 1_001),
                presentation_offset=Time.seconds(1),
                display_transform=VideoDisplayTransform(90, True),
                binding=ContainerStreamBinding(2, StreamKind.VIDEO, 101),
                metadata={"movix.stream": {"camera": "A"}},
            ),
            AudioStream(
                id="audio-1",
                duration=Time.seconds(21),
                sample_rate=48_000,
                binding=ContainerStreamBinding(5, StreamKind.AUDIO, 102),
                metadata={"movix.stream": {"channels": [1, 2]}},
            ),
        ),
        metadata={"movix.asset": {"take": 7}},
    )
    editor = project.edit_timeline("timeline-main")
    editor.add_track(
        track_id="video-track", name="V1", kind=TrackKind.VIDEO,
        metadata={"movix.track": {"role": "picture"}},
    )
    editor.add_track(
        track_id="audio-track", name="A1", kind=TrackKind.AUDIO
    )
    editor.add_track(
        track_id="subtitle-track", name="S1", kind=TrackKind.SUBTITLE
    )
    editor.insert_linked_av_clips(
        video_track_id="video-track",
        audio_track_id="audio-track",
        asset_id="asset-1",
        video_stream_id="video-1",
        audio_stream_id="audio-1",
        at=Time.zero(),
        asset_source_range=TimeRange(
            Time.seconds(1),
            Time.frames(60, FrameRate(30_000, 1_001)),
        ),
        video_clip_id="video-clip",
        audio_clip_id="audio-clip",
        link_id="link-1",
        video_name="Picture",
        audio_name="Sound",
        video_metadata={"movix.clip": {"side": "video"}},
        audio_metadata={"movix.clip": {"side": "audio"}},
    )
    editor.insert_text_clip(
        track_id="subtitle-track",
        text="Hello",
        timeline_range=TimeRange(
            Time.zero(), Time.frames(30, FrameRate(30_000, 1_001))
        ),
        clip_id="text-clip",
        metadata={"movix.clip": {"language": "en"}},
    )
    project._replace_timeline(
        _TargetTimeline(
            id=project.timeline.id,
            name=project.timeline.name,
            tracks=project.timeline.tracks,
            metadata={"movix.timeline": {"b": 2, "a": 1}},
            av_clip_links=project.timeline.av_clip_links,
        )
    )
    return project


def test_v03_round_trip_preserves_complete_target_semantics() -> None:
    project = make_rich_target_project()
    document = project.to_dict()

    restored = _TargetProject.from_dict(deepcopy(document))

    assert restored.to_dict() == document
    assert restored.id == project.id
    assert restored.sequence == project.sequence
    assert restored.timeline.id == project.timeline.id
    assert restored.timeline.tracks == project.timeline.tracks
    assert restored.timeline.av_clip_links == project.timeline.av_clip_links
    assert not hasattr(restored.timeline, "edit_rate")


def test_v03_writer_has_canonical_field_metadata_and_byte_order(tmp_path) -> None:
    project = make_rich_target_project()
    document = project.to_dict()

    assert list(document) == [
        "schema", "id", "name", "metadata", "assets", "sequence", "timeline"
    ]
    assert list(document["sequence"]) == [
        "id", "name", "timeline_id", "program_settings"
    ]
    assert list(document["timeline"]) == [
        "id", "name", "metadata", "tracks", "av_clip_links"
    ]
    assert list(document["metadata"]["movix.project"]) == ["a", "z"]
    assert list(document["timeline"]["metadata"]["movix.timeline"]) == ["a", "b"]
    assert "edit_rate" not in document["timeline"]

    first = _target_project_pretty_bytes(project)
    second = _target_project_pretty_bytes(project)
    target = tmp_path / "project.movix"
    project.save_json(target)
    assert first == second == target.read_bytes()
    assert first.endswith(b"\n")
    assert b"movix.project.v0.3" in first


def test_v03_save_validation_failure_preserves_existing_file(tmp_path) -> None:
    target = tmp_path / "existing.movix"
    original = b"existing project bytes\x00must remain unchanged"
    target.write_bytes(original)
    project = make_rich_target_project()
    project._sequence = Sequence(
        id=project.sequence.id,
        name=project.sequence.name,
        timeline_id="missing-timeline",
        program_settings=project.sequence.program_settings,
    )

    with pytest.raises(core.CoreError) as raised:
        project.save_json(target)

    assert raised.value.code == core.ErrorCode.ENTITY_NOT_FOUND
    assert target.read_bytes() == original


@pytest.mark.parametrize(
    ("mutate", "expected_path"),
    (
        (lambda data: data.__setitem__("main_timeline_id", "timeline-main"), "main_timeline_id"),
        (lambda data: data.__setitem__("sequences", []), "sequences"),
        (lambda data: data.__setitem__("timelines", []), "timelines"),
        (
            lambda data: data["timeline"].__setitem__(
                "edit_rate", {"numerator": 30, "denominator": 1}
            ),
            "timeline.edit_rate",
        ),
        (
            lambda data: data["sequence"]["program_settings"].__setitem__(
                "future", True
            ),
            "sequence.program_settings.future",
        ),
    ),
)
def test_v03_reader_rejects_hybrid_and_unknown_fields(
    mutate: object,
    expected_path: str,
) -> None:
    data = make_rich_target_project().to_dict()
    mutate(data)

    with pytest.raises(ProjectFormatError) as raised:
        target_project_from_dict(data)

    assert raised.value.code == ProjectFormatErrorCode.UNKNOWN_FIELD
    assert raised.value.path == expected_path


@pytest.mark.parametrize("missing", ("sequence", "timeline"))
def test_v03_reader_rejects_zero_sequence_or_graph(missing: str) -> None:
    data = make_rich_target_project().to_dict()
    del data[missing]

    with pytest.raises(ProjectFormatError) as raised:
        target_project_from_dict(data)

    assert raised.value.code == ProjectFormatErrorCode.MISSING_FIELD
    assert raised.value.path == missing


def test_v03_reader_rejects_sequence_graph_reference_conflict() -> None:
    data = make_rich_target_project().to_dict()
    data["sequence"]["timeline_id"] = "other"

    with pytest.raises(ProjectFormatError) as raised:
        target_project_from_dict(data)

    assert raised.value.code == ProjectFormatErrorCode.REFERENCE_ERROR
    assert raised.value.path == "sequence.timeline_id"


def test_v03_reader_rejects_noncanonical_pixel_aspect_ratio() -> None:
    data = make_rich_target_project().to_dict()
    data["sequence"]["program_settings"]["canvas"][
        "pixel_aspect_ratio"
    ] = {"numerator": 2, "denominator": 2}

    with pytest.raises(ProjectFormatError) as raised:
        target_project_from_dict(data)

    assert raised.value.code == ProjectFormatErrorCode.INVALID_FIELD
    assert raised.value.path.endswith("pixel_aspect_ratio")


def test_v03_load_rejects_invalid_json_bytes(tmp_path) -> None:
    path = tmp_path / "broken.movix"
    path.write_bytes(b"{not-json")

    with pytest.raises(ProjectFormatError) as raised:
        _TargetProject.load_json(path)

    assert raised.value.code == ProjectFormatErrorCode.INVALID_JSON


def test_format_error_details_are_finite_defensive_observations() -> None:
    source = {"nested": {"items": [1]}}
    error = ProjectFormatError(
        ProjectFormatErrorCode.INVALID_FIELD,
        "invalid",
        details=source,
    )
    source["nested"]["items"].append(2)
    observed = error.details
    observed["nested"]["items"].append(3)

    assert error.details == {"nested": {"items": [1]}}
    with pytest.raises(TypeError):
        error.details["new"] = True
    with pytest.raises(ValueError):
        ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "invalid",
            details={"nan": float("nan")},
        )


def test_private_v03_foundation_does_not_change_public_v02_writer() -> None:
    project = Project.create(name="Public", project_id="public-project")

    assert core.PROJECT_JSON_SCHEMA == "movix.project.v0.2"
    assert project.to_dict()["schema"] == "movix.project.v0.2"
    assert len(core.__all__) == 40
    for name in (
        "ProjectFormatError",
        "ProjectMigrationIntent",
        "ProjectSemanticSnapshot",
        "ProgramSettings",
        "Sequence",
    ):
        assert name not in core.__all__
        assert not hasattr(core, name)

    with pytest.raises(TypeError):
        _target_project_pretty_bytes(project)
