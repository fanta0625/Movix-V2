from dataclasses import FrozenInstanceError
from fractions import Fraction
from inspect import signature

import pytest

from movix.core import (
    Asset,
    CoreError,
    ErrorCode,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
)
from movix.core._expected_media_baseline import (
    ExpectedMediaBaseline,
    PhysicalStreamSignature,
)
from movix.core._media_target import (
    LocalSemanticMediaTarget,
    OpaqueLegacyMediaTarget,
    MediaPathFlavor,
)


def target() -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/media/camera.mov")


def opaque_target() -> OpaqueLegacyMediaTarget:
    return OpaqueLegacyMediaTarget("legacy://camera")


def baseline() -> ExpectedMediaBaseline:
    return ExpectedMediaBaseline(
        signature_kind="lightweight_file_stream.v0.1",
        file_identity="file-identity",
        size_bytes=100,
        modified_time_ns=200,
        physical_streams=(
            PhysicalStreamSignature(
                container_stream_index=0,
                format_stream_id=1,
                kind=StreamKind.AUDIO,
                time_base=Fraction(1, 48_000),
                first_presentation_time=Time(0, 48_000),
                presentation_offset=Time(0, 48_000),
                duration=Time(480_000, 48_000),
                frame_rate_mode=None,
                frame_rate=None,
                display_transform=None,
                coded_width_pixels=None,
                coded_height_pixels=None,
                pixel_aspect_ratio=None,
                sample_rate=48_000,
            ),
        ),
    )


def streams() -> tuple[object, ...]:
    from movix.core import VideoStream

    return (VideoStream(id="video-0"),)


def make_asset(
    semantic_media_target: object = None,
    expected_media_baseline: object = None,
) -> Asset:
    if semantic_media_target is None:
        semantic_media_target = target()
    return Asset(
        id="asset-1",
        name="Camera",
        semantic_media_target=semantic_media_target,  # type: ignore[arg-type]
        expected_media_baseline=expected_media_baseline,  # type: ignore[arg-type]
        streams=streams(),  # type: ignore[arg-type]
    )


def test_asset_accepts_local_target_with_or_without_baseline() -> None:
    without_baseline = make_asset()
    with_baseline = make_asset(expected_media_baseline=baseline())

    assert without_baseline.semantic_media_target == target()
    assert without_baseline.expected_media_baseline is None
    assert with_baseline.expected_media_baseline == baseline()


def test_asset_accepts_opaque_target_only_without_baseline() -> None:
    asset = make_asset(semantic_media_target=opaque_target())

    assert asset.semantic_media_target == opaque_target()
    assert asset.expected_media_baseline is None


def test_asset_rejects_baseline_on_opaque_target() -> None:
    with pytest.raises(CoreError) as raised:
        make_asset(
            semantic_media_target=opaque_target(),
            expected_media_baseline=baseline(),
        )

    assert raised.value.code == ErrorCode.INVALID_ASSET
    assert raised.value.path == "expected_media_baseline"
    assert raised.value.details["reason"] == "opaque_target_baseline_conflict"


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("semantic_media_target", object()),
        ("expected_media_baseline", object()),
    ),
)
def test_asset_rejects_invalid_target_or_baseline_type(
    field: str, value: object
) -> None:
    kwargs = {field: value}
    with pytest.raises(CoreError) as raised:
        make_asset(**kwargs)

    assert raised.value.code == ErrorCode.INVALID_ASSET
    assert raised.value.path == field


def test_asset_is_frozen_slotted_and_has_no_uri_owner() -> None:
    asset = make_asset()

    assert not hasattr(asset, "__dict__")
    assert not hasattr(asset, "uri")
    assert asset.streams == tuple(asset.streams)
    with pytest.raises(FrozenInstanceError):
        asset.name = "Changed"  # type: ignore[misc]


def test_target_and_baseline_values_keep_equality_and_hash_contracts() -> None:
    assert target() == target()
    assert hash(target()) == hash(target())
    assert baseline() == baseline()
    assert hash(baseline()) == hash(baseline())


def test_project_add_asset_uses_target_and_rejects_uri() -> None:
    project = Project.create(
        name="Project",
        project_id="project-1",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )

    asset = project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=target(),
        expected_media_baseline=baseline(),
        streams=streams(),  # type: ignore[arg-type]
    )

    assert project.assets == (asset,)
    assert asset.semantic_media_target == target()
    assert asset.expected_media_baseline == baseline()
    assert "uri" not in signature(Project.add_asset).parameters

    with pytest.raises(TypeError):
        project.add_asset(
            asset_id="asset-2",
            name="Legacy",
            uri="media/legacy.mov",  # type: ignore[call-arg]
            streams=streams(),  # type: ignore[arg-type]
        )


def test_project_rejects_duplicate_asset_id_with_target_input() -> None:
    project = Project.create(
        name="Project",
        project_id="project-1",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=target(),
        streams=streams(),  # type: ignore[arg-type]
    )

    with pytest.raises(CoreError) as raised:
        project.add_asset(
            asset_id="asset-1",
            name="Duplicate",
            semantic_media_target=target(),
            streams=streams(),  # type: ignore[arg-type]
        )

    assert raised.value.code == ErrorCode.DUPLICATE_ID
