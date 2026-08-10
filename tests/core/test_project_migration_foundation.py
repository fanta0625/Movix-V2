import json
from copy import deepcopy
from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    Project as NativeProject,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
)
from movix.core.models import Project
from movix.core._project_migration import (
    ProjectMigrationError,
    ProjectMigrationErrorCode,
    ProjectMigrationIntent,
    ProjectMigrationKind,
    ProjectMigrationMode,
    migrate_legacy_project,
)
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core._media_locator_codec import ProjectDocumentContext
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor
from tests.core.support import legacy_project_to_dict


def make_settings(rate: FrameRate = FrameRate(25, 1)) -> ProgramSettings:
    return ProgramSettings(
        rate,
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def source_context() -> ProjectDocumentContext:
    return ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.mov")


def make_intent(
    *,
    mode: ProjectMigrationMode = ProjectMigrationMode.USE_EXISTING_GRAPH,
    timeline_id: str = "timeline-main",
    timeline_name: str | None = None,
    rate: FrameRate = FrameRate(25, 1),
) -> ProjectMigrationIntent:
    return ProjectMigrationIntent(
        mode=mode,
        sequence_id="sequence-main",
        sequence_name="Program",
        timeline_id=timeline_id,
        timeline_name=timeline_name,
        program_settings=make_settings(rate),
    )


def make_rich_legacy_project() -> Project:
    project = Project(
        id="legacy-project",
        name="Legacy",
        metadata={"movix.project": {"nested": [1, {"a": True}]}},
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
                frame_rate=FrameRate(25, 1),
                presentation_offset=Time.seconds(1),
                display_transform=VideoDisplayTransform(270, True),
                binding=ContainerStreamBinding(2, StreamKind.VIDEO, 101),
                metadata={"movix.stream": {"kind": "picture"}},
            ),
            AudioStream(
                id="audio-1",
                duration=Time.seconds(21),
                sample_rate=48_000,
                binding=ContainerStreamBinding(5, StreamKind.AUDIO, None),
                metadata={"movix.stream": {"channels": [1, 2]}},
            ),
        ),
        metadata={"movix.asset": {"take": 3}},
    )
    timeline = project.create_timeline(
        timeline_id="timeline-main",
        name="Legacy Main",
        edit_rate=FrameRate(25, 1),
        metadata={"movix.timeline": {"locked": False}},
    )
    project.set_main_timeline(timeline.id)
    editor = project.edit_timeline(timeline.id)
    editor.add_track(track_id="video-track", name="V1", kind=TrackKind.VIDEO)
    editor.add_track(track_id="audio-track", name="A1", kind=TrackKind.AUDIO)
    editor.insert_linked_av_clips(
        video_track_id="video-track",
        audio_track_id="audio-track",
        asset_id="asset-1",
        video_stream_id="video-1",
        audio_stream_id="audio-1",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
        video_clip_id="video-clip",
        audio_clip_id="audio-clip",
        link_id="link-1",
        video_metadata={"movix.clip": {"side": "video"}},
        audio_metadata={"movix.clip": {"side": "audio"}},
    )
    return project


def test_single_timeline_migration_is_lossless_and_does_not_read_main() -> None:
    legacy = make_rich_legacy_project()
    legacy.set_main_timeline(None)
    source = legacy_project_to_dict(
        legacy, asset_locators={"asset-1": "media/camera.mov"}
    )
    before = deepcopy(source)

    result = migrate_legacy_project(
        source, source_context=source_context(), intent=make_intent()
    )

    assert source == before
    assert result.source_schema == "movix.project.v0.2"
    assert result.target_schema == "movix.project.v0.4"
    assert result.kind == ProjectMigrationKind.LOSSLESS_EXISTING_GRAPH
    assert result.source_timeline_id == "timeline-main"
    target = result.project
    assert target.id == legacy.id
    assert target.name == legacy.name
    assert target.metadata == legacy.metadata
    assert target.assets == legacy.assets
    assert target.timeline.id == legacy.timelines[0].id
    assert target.timeline.name == legacy.timelines[0].name
    assert target.timeline.metadata == legacy.timelines[0].metadata
    assert target.timeline.tracks == legacy.timelines[0].tracks
    assert target.timeline.av_clip_links == legacy.timelines[0].av_clip_links
    assert target.sequence.program_settings.edit_rate == legacy.timelines[0].edit_rate
    assert not hasattr(target.timeline, "edit_rate")


def test_zero_timeline_requires_explicit_empty_graph_and_preserves_assets() -> None:
    legacy = Project(id="zero-project", name="Zero")
    legacy.add_asset(
        asset_id="asset-1",
        name="Audio",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/project/media/audio.wav"
        ),
        streams=(AudioStream(id="audio-1", duration=Time.seconds(5), sample_rate=48_000),),
    )
    source = legacy_project_to_dict(
        legacy, asset_locators={"asset-1": "media/audio.wav"}
    )

    with pytest.raises(ProjectMigrationError) as rejected:
        migrate_legacy_project(
            source, source_context=source_context(), intent=make_intent()
        )
    assert rejected.value.code == ProjectMigrationErrorCode.TIMELINE_TARGET_MISMATCH

    result = migrate_legacy_project(
        source,
        source_context=source_context(),
        intent=make_intent(
            mode=ProjectMigrationMode.CREATE_EMPTY_GRAPH,
            timeline_id="created-timeline",
            timeline_name="Created",
        ),
    )
    assert result.kind == ProjectMigrationKind.EXPLICIT_EMPTY_GRAPH
    assert result.source_timeline_id is None
    assert result.project.timeline.id == "created-timeline"
    assert result.project.timeline.name == "Created"
    assert result.project.timeline.tracks == ()
    assert result.project.assets[0].id == "asset-1"


def test_multiple_timelines_are_always_typed_blocked_without_source_changes() -> None:
    legacy = make_rich_legacy_project()
    legacy.create_timeline(
        timeline_id="timeline-extra",
        name="Extra",
        edit_rate=FrameRate(25, 1),
    )
    legacy.set_main_timeline("timeline-main")
    source = legacy_project_to_dict(
        legacy, asset_locators={"asset-1": "media/camera.mov"}
    )
    before = deepcopy(source)

    with pytest.raises(ProjectMigrationError) as raised:
        migrate_legacy_project(
            source, source_context=source_context(), intent=make_intent()
        )

    assert raised.value.code == ProjectMigrationErrorCode.TIMELINE_COUNT_UNSUPPORTED
    assert source == before
    assert len(source["timelines"]) == 2


@pytest.mark.parametrize(
    ("intent", "code"),
    (
        (
            make_intent(timeline_id="wrong"),
            ProjectMigrationErrorCode.TIMELINE_TARGET_MISMATCH,
        ),
        (
            make_intent(rate=FrameRate(30, 1)),
            ProjectMigrationErrorCode.EDIT_RATE_MISMATCH,
        ),
        (
            make_intent(
                mode=ProjectMigrationMode.CREATE_EMPTY_GRAPH,
                timeline_name="New",
            ),
            ProjectMigrationErrorCode.TIMELINE_TARGET_MISMATCH,
        ),
    ),
)
def test_single_timeline_rejects_identity_rate_and_mode_mismatch(
    intent: ProjectMigrationIntent,
    code: ProjectMigrationErrorCode,
) -> None:
    source = legacy_project_to_dict(
        make_rich_legacy_project(),
        asset_locators={"asset-1": "media/camera.mov"},
    )
    before = deepcopy(source)

    with pytest.raises(ProjectMigrationError) as raised:
        migrate_legacy_project(
            source, source_context=source_context(), intent=intent
        )

    assert raised.value.code == code
    assert source == before


def test_v01_historical_mapping_can_enter_explicit_single_graph_migration() -> None:
    source = {
        "schema": "movix.project.v0.1",
        "id": "v01-project",
        "name": "V01",
        "main_timeline_id": "timeline-main",
        "metadata": {},
        "assets": [],
        "timelines": [
            {
                "id": "timeline-main",
                "name": "Main",
                "edit_rate": {"numerator": 25, "denominator": 1},
                "metadata": {},
                "tracks": [],
            }
        ],
    }

    result = migrate_legacy_project(
        source, source_context=source_context(), intent=make_intent()
    )

    assert result.source_schema == "movix.project.v0.1"
    assert result.target_schema == "movix.project.v0.4"


def test_legacy_mapping_and_parsed_project_have_no_writable_alias(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.core._project_migration as migration

    source = legacy_project_to_dict(
        make_rich_legacy_project(),
        asset_locators={"asset-1": "media/camera.mov"},
    )
    parsed: list[Project] = []
    original = migration._parse_legacy_project

    def capture(
        data: object, *, source_context: ProjectDocumentContext
    ) -> Project:
        project = original(data, source_context=source_context)
        parsed.append(project)
        return project

    monkeypatch.setattr(migration, "_parse_legacy_project", capture)
    result = migrate_legacy_project(
        source, source_context=source_context(), intent=make_intent()
    )
    source["metadata"]["movix.project"]["nested"].append("changed")
    parsed[0].add_asset(
        asset_id="later",
        name="Later",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/project/later.wav"
        ),
        streams=(AudioStream(id="later-stream", duration=Time.seconds(1)),),
    )

    assert result.project.metadata == {"movix.project": {"nested": [1, {"a": True}]}}
    assert tuple(asset.id for asset in result.project.assets) == ("asset-1",)


def test_migration_intent_has_closed_typed_value_rules() -> None:
    with pytest.raises(TypeError):
        ProjectMigrationIntent(
            mode="use_existing_graph",
            sequence_id="s",
            sequence_name="S",
            timeline_id="t",
            timeline_name=None,
            program_settings=make_settings(),
        )
    with pytest.raises(ValueError):
        make_intent(timeline_id=" ")
    with pytest.raises(ValueError):
        ProjectMigrationIntent(
            mode=ProjectMigrationMode.USE_EXISTING_GRAPH,
            sequence_id="s",
            sequence_name="S",
            timeline_id="t",
            timeline_name="not-allowed",
            program_settings=make_settings(),
        )


def test_public_reader_is_strict_and_legacy_uses_explicit_migration() -> None:
    legacy = legacy_project_to_dict(
        make_rich_legacy_project(),
        asset_locators={"asset-1": "media/camera.mov"},
    )
    with pytest.raises(ProjectMigrationError) as required:
        NativeProject.from_dict(legacy)
    assert required.value.code == ProjectMigrationErrorCode.PARAMETERS_REQUIRED

    target = migrate_legacy_project(
        legacy, source_context=source_context(), intent=make_intent()
    ).project
    assert target.id == legacy["id"]


def test_migration_error_details_are_defensive() -> None:
    source = {"nested": {"items": [1]}}
    error = ProjectMigrationError(
        ProjectMigrationErrorCode.PARAMETER_INVALID,
        "invalid",
        details=source,
    )
    source["nested"]["items"].append(2)
    error.details["nested"]["items"].append(3)

    assert error.details == {"nested": {"items": [1]}}
    with pytest.raises(TypeError):
        error.details["new"] = True


@pytest.mark.parametrize("multiple", (False, True))
def test_legacy_load_never_changes_source_bytes(
    tmp_path, multiple: bool
) -> None:
    legacy = make_rich_legacy_project()
    if multiple:
        legacy.create_timeline(
            timeline_id="timeline-extra",
            name="Extra",
            edit_rate=FrameRate(25, 1),
        )
    source = json.dumps(
        legacy_project_to_dict(
            legacy, asset_locators={"asset-1": "media/camera.mov"}
        ),
        ensure_ascii=False,
        indent=2,
    ).encode(
        "utf-8"
    )
    path = tmp_path / "legacy.movix.json"
    path.write_bytes(source)

    with pytest.raises(ProjectMigrationError) as required:
        NativeProject.load_json(path)
    assert required.value.code is ProjectMigrationErrorCode.PARAMETERS_REQUIRED
    if multiple:
        with pytest.raises(ProjectMigrationError) as unsupported:
            migrate_legacy_project(
                legacy_project_to_dict(
                    legacy, asset_locators={"asset-1": "media/camera.mov"}
                ),
                source_context=source_context(),
                intent=make_intent(),
            )
        assert unsupported.value.code is (
            ProjectMigrationErrorCode.TIMELINE_COUNT_UNSUPPORTED
        )
    else:
        assert migrate_legacy_project(
            legacy_project_to_dict(
                legacy, asset_locators={"asset-1": "media/camera.mov"}
            ),
            source_context=source_context(),
            intent=make_intent(),
        ).project.id == legacy.id
    assert path.read_bytes() == source
