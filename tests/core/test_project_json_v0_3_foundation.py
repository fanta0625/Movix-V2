from __future__ import annotations

from copy import deepcopy
from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    Timeline,
    VideoDisplayTransform,
    VideoStream,
)
from movix.core._media_locator_codec import ProjectDocumentContext
from movix.core._media_target import (
    LocalSemanticMediaTarget,
    OpaqueLegacyMediaTarget,
    MediaPathFlavor,
)
from movix.core._project_json_v03 import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    target_project_from_dict,
)
from movix.core._project_migration import (
    ProjectMigrationError,
    ProjectMigrationErrorCode,
    migrate_legacy_project,
)
from movix.core._project_semantic_snapshot import create_project_semantic_snapshot
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from tests.core.support import legacy_v03_project_to_dict


def _context() -> ProjectDocumentContext:
    return ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.mov")


def make_rich_target_project() -> Project:
    project = Project.create(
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
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/project/media/camera.mov"
        ),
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
        track_id="video-track",
        name="V1",
        kind=TrackKind.VIDEO,
        metadata={"movix.track": {"role": "picture"}},
    )
    editor.add_track(track_id="audio-track", name="A1", kind=TrackKind.AUDIO)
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
        Timeline(
            id=project.timeline.id,
            name=project.timeline.name,
            tracks=project.timeline.tracks,
            metadata={"movix.timeline": {"b": 2, "a": 1}},
            av_clip_links=project.timeline.av_clip_links,
        )
    )
    return project


def _rich_document() -> dict[str, object]:
    return legacy_v03_project_to_dict(
        make_rich_target_project(),
        asset_locators={"asset-1": "media/camera.mov"},
    )


def _minimal_document() -> dict[str, object]:
    return {
        "schema": "movix.project.v0.3",
        "id": "legacy-v03",
        "name": "Legacy v0.3",
        "metadata": {},
        "assets": [],
        "sequence": {
            "id": "sequence-main",
            "name": "Program",
            "timeline_id": "timeline-main",
            "program_settings": {
                "edit_rate": {"numerator": 25, "denominator": 1},
                "canvas": {
                    "width_pixels": 1_920,
                    "height_pixels": 1_080,
                    "pixel_aspect_ratio": {"numerator": 1, "denominator": 1},
                },
            },
        },
        "timeline": {
            "id": "timeline-main",
            "name": "Main",
            "metadata": {},
            "tracks": [],
            "av_clip_links": [],
        },
    }


def test_v03_rich_document_migrates_without_losing_project_semantics() -> None:
    source_project = make_rich_target_project()
    source = legacy_v03_project_to_dict(
        source_project,
        asset_locators={"asset-1": "media/camera.mov"},
    )
    before = deepcopy(source)

    result = migrate_legacy_project(source, source_context=_context())

    assert source == before
    assert result.source_schema == "movix.project.v0.3"
    assert result.target_schema == "movix.project.v0.4"
    assert result.project.id == source_project.id
    assert result.project.sequence == source_project.sequence
    assert result.project.timeline == source_project.timeline
    assert result.project.metadata == source_project.metadata
    assert result.project.assets[0].semantic_media_target == LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX, "/project/media/camera.mov"
    )
    assert result.project.assets[0].expected_media_baseline is None
    assert create_project_semantic_snapshot(result.project) == create_project_semantic_snapshot(
        source_project
    )


def test_v03_direct_reader_requires_explicit_migration_context() -> None:
    with pytest.raises(ProjectMigrationError) as raised:
        target_project_from_dict(_minimal_document())
    assert raised.value.code == ProjectMigrationErrorCode.PARAMETERS_REQUIRED

    result = migrate_legacy_project(_minimal_document(), source_context=_context())
    assert result.project.id == "legacy-v03"


@pytest.mark.parametrize(
    ("mutate", "expected_path"),
    (
        (lambda data: data.__setitem__("future", True), "future"),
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
def test_v03_migration_rejects_unknown_and_hybrid_fields(
    mutate: object,
    expected_path: str,
) -> None:
    data = _rich_document()
    mutate(data)  # type: ignore[operator]

    with pytest.raises(ProjectFormatError) as raised:
        migrate_legacy_project(data, source_context=_context())

    assert raised.value.code == ProjectFormatErrorCode.UNKNOWN_FIELD
    assert raised.value.path == expected_path


@pytest.mark.parametrize("missing", ("sequence", "timeline"))
def test_v03_migration_rejects_missing_sequence_or_timeline(missing: str) -> None:
    data = _rich_document()
    del data[missing]

    with pytest.raises(ProjectFormatError) as raised:
        migrate_legacy_project(data, source_context=_context())

    assert raised.value.code == ProjectFormatErrorCode.MISSING_FIELD
    assert raised.value.path == missing


def test_v03_migration_rejects_sequence_timeline_reference_conflict() -> None:
    data = _rich_document()
    data["sequence"]["timeline_id"] = "other"  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as raised:
        migrate_legacy_project(data, source_context=_context())

    assert raised.value.code == ProjectFormatErrorCode.REFERENCE_ERROR
    assert raised.value.path == "sequence.timeline_id"


@pytest.mark.parametrize(
    ("path", "mutate"),
    (
        (
            "sequence.program_settings.canvas",
            lambda data: data["sequence"]["program_settings"]["canvas"].__setitem__(
                "future", True
            ),
        ),
        (
            "sequence.program_settings.canvas.pixel_aspect_ratio",
            lambda data: data["sequence"]["program_settings"]["canvas"][
                "pixel_aspect_ratio"
            ].__setitem__("future", True),
        ),
    ),
)
def test_v03_program_settings_and_canvas_are_closed(
    path: str,
    mutate: object,
) -> None:
    data = _rich_document()
    mutate(data)  # type: ignore[operator]

    with pytest.raises(ProjectFormatError) as raised:
        migrate_legacy_project(data, source_context=_context())

    assert raised.value.code == ProjectFormatErrorCode.UNKNOWN_FIELD
    assert raised.value.path == f"{path}.future"


def test_v03_migration_rejects_noncanonical_pixel_aspect_ratio() -> None:
    data = _rich_document()
    data["sequence"]["program_settings"]["canvas"][
        "pixel_aspect_ratio"
    ] = {"numerator": 2, "denominator": 2}  # type: ignore[index]

    with pytest.raises(ProjectFormatError) as raised:
        migrate_legacy_project(data, source_context=_context())

    assert raised.value.code == ProjectFormatErrorCode.INVALID_FIELD
    assert raised.value.path.endswith("pixel_aspect_ratio")


def test_v03_format_error_details_are_finite_defensive_observations() -> None:
    source = {"nested": {"items": [1]}}
    error = ProjectFormatError(
        ProjectFormatErrorCode.INVALID_FIELD,
        "invalid",
        details=source,
    )
    source["nested"]["items"].append(2)  # type: ignore[index]
    observed = error.details
    observed["nested"]["items"].append(3)  # type: ignore[index]

    assert error.details == {"nested": {"items": [1]}}
    with pytest.raises(TypeError):
        error.details["new"] = True  # type: ignore[index]
    with pytest.raises(ValueError):
        ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "invalid",
            details={"nan": float("nan")},
        )


def test_v03_source_mapping_is_unchanged_on_success_and_failure() -> None:
    success = _rich_document()
    success_before = deepcopy(success)
    migrate_legacy_project(success, source_context=_context())
    assert success == success_before

    failure = _rich_document()
    failure["unknown"] = True
    failure_before = deepcopy(failure)
    with pytest.raises(ProjectFormatError):
        migrate_legacy_project(failure, source_context=_context())
    assert failure == failure_before


def test_v03_asset_locators_migrate_relative_local_and_opaque_without_io() -> None:
    data = _rich_document()
    template = deepcopy(data["assets"][0])  # type: ignore[index]
    assets = []
    for asset_id, locator in (
        ("asset-absolute", "/project/media/absolute.mov"),
        ("asset-relative", "media/relative.mov"),
        ("asset-opaque", "s3://bucket/object.mov"),
    ):
        asset = deepcopy(template)
        asset["id"] = asset_id
        asset["uri"] = locator
        assets.append(asset)
    data["assets"] = assets
    data["timeline"]["tracks"] = []  # type: ignore[index]
    data["timeline"]["av_clip_links"] = []  # type: ignore[index]

    result = migrate_legacy_project(data, source_context=_context())

    targets = [asset.semantic_media_target for asset in result.project.assets]
    assert targets == [
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/absolute.mov"),
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/relative.mov"),
        OpaqueLegacyMediaTarget("s3://bucket/object.mov"),
    ]
    assert all(asset.expected_media_baseline is None for asset in result.project.assets)
