"""Contract tests for the persisted media validation evidence level (v0.19)."""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.core import (
    AudioStream,
    CoreError,
    ErrorCode,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    MediaValidationFailure,
    MediaValidationRecord,
    MediaValidationState,
    Project,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core._project import Project as _Project
from movix.core._project_codec import PROJECT_JSON_SCHEMA, project_to_dict

from .support import (
    expect_core_error,
    make_empty_project,
    project_document_context,
    round_trip_project,
)


def _project() -> Project:
    return make_empty_project(name="Validation project", project_id="project-1")


def _target() -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/project/media/camera-a.mp4",
    )


def _provisional_streams() -> tuple[VideoStream, AudioStream]:
    return (
        VideoStream(id="video-0", duration=None),
        AudioStream(id="audio-0", duration=None, sample_rate=48_000),
    )


def test_record_default_is_full_scan_ready() -> None:
    record = MediaValidationRecord()
    assert record.state is MediaValidationState.FULL_SCAN_READY
    assert record.declared_frame_rate is None
    assert record.failure is None
    assert record.is_full_scan_ready


def test_ready_record_forbids_declared_rate_and_failure() -> None:
    expect_core_error(
        lambda: MediaValidationRecord(
            MediaValidationState.FULL_SCAN_READY,
            declared_frame_rate=FrameRate(30, 1),
        ),
        ErrorCode.INVALID_ASSET,
    )
    expect_core_error(
        lambda: MediaValidationRecord(
            MediaValidationState.FULL_SCAN_READY,
            failure=MediaValidationFailure.MEDIA_PROBE_FAILED,
        ),
        ErrorCode.INVALID_ASSET,
    )


def test_failed_record_requires_failure_token() -> None:
    expect_core_error(
        lambda: MediaValidationRecord(MediaValidationState.FULL_SCAN_FAILED),
        ErrorCode.INVALID_ASSET,
    )


def test_classmethod_shapes() -> None:
    pending = MediaValidationRecord.pending(FrameRate(30_000, 1_001))
    assert pending.state is MediaValidationState.FULL_SCAN_PENDING
    assert pending.declared_frame_rate == FrameRate(30_000, 1_001)
    failed = MediaValidationRecord.failed(
        MediaValidationFailure.MEDIA_FILE_MISSING,
        declared_frame_rate=FrameRate(25, 1),
    )
    assert failed.state is MediaValidationState.FULL_SCAN_FAILED
    assert failed.failure is MediaValidationFailure.MEDIA_FILE_MISSING


def test_provisional_asset_keeps_unknown_cadence() -> None:
    project = _project()
    asset = project.add_asset(
        asset_id="asset-1",
        name="Provisional",
        semantic_media_target=_target(),
        streams=_provisional_streams(),
        validation=MediaValidationRecord.pending(FrameRate(30, 1)),
    )
    video = asset.streams[0]
    assert isinstance(video, VideoStream)
    assert video.frame_rate_mode is VideoFrameRateMode.UNKNOWN
    assert video.frame_rate is None
    assert asset.validation.state is MediaValidationState.FULL_SCAN_PENDING


def test_provisional_asset_rejects_claimed_cadence() -> None:
    project = _project()
    expect_core_error(
        lambda: project.add_asset(
            asset_id="asset-1",
            name="Provisional",
            semantic_media_target=_target(),
            streams=(
                VideoStream(
                    id="video-0",
                    duration=None,
                    frame_rate=FrameRate(30, 1),
                ),
            ),
            validation=MediaValidationRecord.pending(),
        ),
        ErrorCode.INVALID_ASSET,
    )


def test_full_scan_ready_asset_round_trips_through_v0_19() -> None:
    project = _project()
    project.add_asset(
        asset_id="asset-1",
        name="Verified",
        semantic_media_target=_target(),
        streams=(VideoStream(id="video-0", frame_rate=FrameRate(30, 1)),),
    )
    document = project_to_dict(
        project,
        target_context=project_document_context(Path("/project/test.movix")),
    )
    assert document["schema"] == PROJECT_JSON_SCHEMA
    assert document["assets"][0]["validation"] == {
        "state": "full_scan_ready",
        "declared_frame_rate": None,
        "failure": None,
    }
    reopened = round_trip_project(project)
    assert reopened.assets[0].validation == MediaValidationRecord()


def test_provisional_and_failed_records_round_trip() -> None:
    project = _project()
    project.add_asset(
        asset_id="asset-1",
        name="Pending",
        semantic_media_target=_target(),
        streams=_provisional_streams(),
        validation=MediaValidationRecord.pending(FrameRate(30_000, 1_001)),
    )
    project.add_asset(
        asset_id="asset-2",
        name="Failed",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/camera-b.mp4",
        ),
        streams=_provisional_streams(),
        validation=MediaValidationRecord.failed(
            MediaValidationFailure.CADENCE_EVIDENCE_INCOMPLETE,
            declared_frame_rate=FrameRate(25, 1),
        ),
    )
    document = project_to_dict(
        project,
        target_context=project_document_context(Path("/project/test.movix")),
    )
    assert document["assets"][0]["validation"] == {
        "state": "full_scan_pending",
        "declared_frame_rate": {"numerator": 30_000, "denominator": 1_001},
        "failure": None,
    }
    assert document["assets"][1]["validation"] == {
        "state": "full_scan_failed",
        "declared_frame_rate": {"numerator": 25, "denominator": 1},
        "failure": "cadence_evidence_incomplete",
    }
    reopened = round_trip_project(project)
    assert reopened.get_asset("asset-1").validation.state is (
        MediaValidationState.FULL_SCAN_PENDING
    )
    assert reopened.get_asset("asset-2").validation.failure is (
        MediaValidationFailure.CADENCE_EVIDENCE_INCOMPLETE
    )


@pytest.mark.parametrize(
    "validation_document",
    [
        {"state": "quick_ready", "declared_frame_rate": None, "failure": None},
        {"state": "full_scan_ready", "declared_frame_rate": None, "failure": "media_probe_failed"},
        {"state": "full_scan_failed", "declared_frame_rate": None, "failure": None},
        {"state": "full_scan_pending", "declared_frame_rate": None},
        {
            "state": "full_scan_ready",
            "declared_frame_rate": {"numerator": 30, "denominator": 1},
            "failure": None,
        },
    ],
)
def test_validation_document_rejects_invalid_shapes(
    validation_document: dict[str, object],
) -> None:
    from movix.core._project_codec import project_from_dict

    project = _project()
    project.add_asset(
        asset_id="asset-1",
        name="Verified",
        semantic_media_target=_target(),
        streams=(VideoStream(id="video-0", frame_rate=FrameRate(30, 1)),),
    )
    document = project_to_dict(
        project,
        target_context=project_document_context(Path("/project/test.movix")),
    )
    document["assets"][0]["validation"] = validation_document
    with pytest.raises(Exception):
        project_from_dict(
            document,
            source_context=project_document_context(Path("/project/test.movix")),
        )


def test_legacy_document_without_validation_is_rejected() -> None:
    from movix.core._project_codec import project_from_dict

    project = _project()
    project.add_asset(
        asset_id="asset-1",
        name="Verified",
        semantic_media_target=_target(),
        streams=(VideoStream(id="video-0", frame_rate=FrameRate(30, 1)),),
    )
    document = project_to_dict(
        project,
        target_context=project_document_context(Path("/project/test.movix")),
    )
    document["assets"][0].pop("validation")
    with pytest.raises(Exception):
        project_from_dict(
            document,
            source_context=project_document_context(Path("/project/test.movix")),
        )
    assert _Project is not None
