"""One-transaction media validation updates.

The validation evidence level is persisted Project truth, so a provisional
import, a finalized full scan and a verification failure must each be exactly
one history entry with the matching dirty/revision effect, and a rejected
update must leave the Project untouched.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.core import (
    AudioStream,
    CoreError,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    MediaValidationFailure,
    MediaValidationRecord,
    MediaValidationState,
    StreamKind,
    Time,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core._expected_media_baseline import (
    ExpectedMediaBaseline,
    PhysicalStreamSignature,
)
from movix.core._project_codec import project_to_bytes
from movix.core import ProjectDocumentContext
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    SetAssetMediaValidationEdit,
    build_media_validation_candidate,
)

from tests.app.test_track_add_remove import stage_session
from tests.core.support import make_empty_project


def _project():
    project = make_empty_project(name="Validation", project_id="project-validation")
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/camera.mov"
        ),
        streams=(
            VideoStream(id="video-0", duration=None),
            AudioStream(id="audio-0", duration=None, sample_rate=48_000),
        ),
        validation=MediaValidationRecord.pending(FrameRate(25, 1)),
    )
    return project


def _session():
    _, session = stage_session(project=_project())
    return session


def _execute(session, operations):
    return session.editing.execute(
        ProjectEditRequest(
            expected=session.observe().editing.version,
            operations=tuple(operations),
            name="Media validation",
        )
    )


def _full_streams() -> tuple[VideoStream, AudioStream]:
    return (
        VideoStream(id="video-0", duration=Time.seconds(2), frame_rate=FrameRate(25, 1)),
        AudioStream(id="audio-0", duration=Time.seconds(2), sample_rate=48_000),
    )


def _full_baseline() -> ExpectedMediaBaseline:
    return ExpectedMediaBaseline(
        signature_kind="lightweight_file_stream.v0.1",
        file_identity="1:1",
        size_bytes=10,
        modified_time_ns=20,
        physical_streams=(
            PhysicalStreamSignature(
                container_stream_index=0,
                format_stream_id=None,
                kind=StreamKind.VIDEO,
                time_base=FrameRate(1, 25).frame_duration.to_fraction(),
                first_presentation_time=Time.zero(),
                presentation_offset=Time.zero(),
                duration=Time.seconds(2),
                frame_rate_mode=VideoFrameRateMode.CONSTANT,
                frame_rate=FrameRate(25, 1),
                display_transform=VideoStream(id="probe").display_transform,
                coded_width_pixels=1_920,
                coded_height_pixels=1_080,
                pixel_aspect_ratio=FrameRate(1, 1).frame_duration.to_fraction(),
                sample_rate=None,
            ),
            PhysicalStreamSignature(
                container_stream_index=1,
                format_stream_id=None,
                kind=StreamKind.AUDIO,
                time_base=FrameRate(1, 48_000).frame_duration.to_fraction(),
                first_presentation_time=Time.zero(),
                presentation_offset=Time.zero(),
                duration=Time.seconds(2),
                frame_rate_mode=None,
                frame_rate=None,
                display_transform=None,
                coded_width_pixels=None,
                coded_height_pixels=None,
                pixel_aspect_ratio=None,
                sample_rate=48_000,
                channel_count=2,
            ),
        ),
    )


def test_finalize_updates_streams_baseline_and_state_in_one_entry() -> None:
    session = _session()
    before = session.observe()
    result = _execute(
        session,
        [
            SetAssetMediaValidationEdit(
                "asset-1",
                MediaValidationRecord(),
                streams=_full_streams(),
                expected_media_baseline=_full_baseline(),
            )
        ],
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    asset = after.project.get_asset("asset-1")
    assert asset.validation.state is MediaValidationState.FULL_SCAN_READY
    assert asset.expected_media_baseline == _full_baseline()
    assert asset.streams[0].frame_rate == FrameRate(25, 1)
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1


def test_failure_records_the_token_without_touching_streams_or_baseline() -> None:
    session = _session()
    original = session.observe().project.get_asset("asset-1")
    result = _execute(
        session,
        [
            SetAssetMediaValidationEdit(
                "asset-1",
                MediaValidationRecord.failed(
                    MediaValidationFailure.CADENCE_EVIDENCE_INCOMPLETE,
                    declared_frame_rate=FrameRate(25, 1),
                ),
            )
        ],
    )
    assert result.status is ProjectEditStatus.COMMITTED
    asset = session.observe().project.get_asset("asset-1")
    assert asset.validation.failure is (
        MediaValidationFailure.CADENCE_EVIDENCE_INCOMPLETE
    )
    assert asset.streams == original.streams
    assert asset.expected_media_baseline == original.expected_media_baseline


def test_undo_and_redo_restore_the_exact_evidence() -> None:
    session = _session()
    _execute(
        session,
        [
            SetAssetMediaValidationEdit(
                "asset-1",
                MediaValidationRecord(),
                streams=_full_streams(),
                expected_media_baseline=_full_baseline(),
            )
        ],
    )
    session.editing.undo(expected=session.observe().editing.version)
    restored = session.observe().project.get_asset("asset-1")
    assert restored.validation.state is MediaValidationState.FULL_SCAN_PENDING
    assert restored.streams[0].frame_rate is None
    session.editing.redo(expected=session.observe().editing.version)
    redone = session.observe().project.get_asset("asset-1")
    assert redone.validation.state is MediaValidationState.FULL_SCAN_READY


def test_same_state_is_a_no_op() -> None:
    session = _session()
    entries = session.observe().editing.history.entry_count
    result = _execute(
        session,
        [
            SetAssetMediaValidationEdit(
                "asset-1",
                MediaValidationRecord.pending(FrameRate(25, 1)),
            )
        ],
    )
    assert result.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.history.entry_count == entries


def test_partial_evidence_is_rejected_before_dispatch() -> None:
    with pytest.raises(TypeError):
        SetAssetMediaValidationEdit(
            "asset-1",
            MediaValidationRecord(),
            streams=_full_streams(),
        )
    with pytest.raises(ValueError):
        SetAssetMediaValidationEdit(
            "asset-1",
            MediaValidationRecord(),
            expected_media_baseline=_full_baseline(),
        )


def test_finalize_preserves_identity_bins_and_confirmed_streams() -> None:
    session = _session()
    before = session.observe().project.get_asset("asset-1")
    result = _execute(
        session,
        [
            SetAssetMediaValidationEdit(
                "asset-1",
                MediaValidationRecord(),
                streams=_full_streams(),
                expected_media_baseline=_full_baseline(),
            )
        ],
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe().project.get_asset("asset-1")
    assert after.id == before.id
    assert after.name == before.name
    assert after.semantic_media_target == before.semantic_media_target
    assert after.confirmed_stream_ids == before.confirmed_stream_ids
    assert after.media_bin_id == before.media_bin_id
    assert after.user_metadata == before.user_metadata
    assert tuple(stream.id for stream in after.streams) == tuple(
        stream.id for stream in before.streams
    )
    assert tuple(stream.binding for stream in after.streams) == tuple(
        stream.binding for stream in before.streams
    )


def test_finalized_document_round_trips(tmp_path: Path) -> None:
    from movix.core._project_codec import project_from_bytes

    session = _session()
    _execute(
        session,
        [
            SetAssetMediaValidationEdit(
                "asset-1",
                MediaValidationRecord(),
                streams=_full_streams(),
                expected_media_baseline=_full_baseline(),
            )
        ],
    )
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/media/edit.movix")
    payload = project_to_bytes(
        session.observe().project, target_context=context
    )
    reopened = project_from_bytes(payload, source_context=context)
    asset = reopened.get_asset("asset-1")
    assert asset.validation == MediaValidationRecord()
    assert asset.expected_media_baseline == _full_baseline()


@pytest.mark.parametrize(
    "operation",
    [
        lambda: SetAssetMediaValidationEdit("asset-1", "ready"),  # type: ignore[arg-type]
        lambda: SetAssetMediaValidationEdit(
            "asset-1",
            MediaValidationRecord(),
            expected_media_baseline=_full_baseline(),
        ),
        lambda: SetAssetMediaValidationEdit(
            "asset-1",
            MediaValidationRecord(),
            streams=(),
            expected_media_baseline=_full_baseline(),
        ),
    ],
)
def test_edit_payload_shape_is_closed(operation) -> None:
    with pytest.raises((TypeError, ValueError, CoreError)):
        operation()


def _incompatible_project():
    """A provisional Clip whose source window only admitted unknown cadence."""

    from movix.core import ConformPolicy, Time, TimeRange, TrackKind
    from tests.core.support import insert_media_clip

    project = make_empty_project(
        name="Incompatible",
        project_id="project-incompatible",
        edit_rate=FrameRate(30, 1),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/camera.mov"
        ),
        streams=(VideoStream(id="video-0", duration=Time.seconds(2)),),
        validation=MediaValidationRecord.pending(),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        project,
        track_id="track-v1",
        clip_id="clip-1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time(4, 30)),
        conform=ConformPolicy.NONE,
    )
    return project


def _verified_update(project):
    from movix.app.media_validation import MediaValidationUpdate

    asset = project.get_asset("asset-1")
    return MediaValidationUpdate(
        "asset-1",
        MediaValidationRecord(),
        (
            VideoStream(
                id="video-0",
                duration=Time.seconds(2),
                frame_rate=FrameRate(25, 1),
            ),
        ),
        _full_baseline(),
        "transaction-incompatible",
    )


def test_candidate_builder_rejects_facts_the_edits_cannot_admit() -> None:
    from movix.core import CoreError

    project = _incompatible_project()
    update = _verified_update(project)
    with pytest.raises(CoreError):
        build_media_validation_candidate(project, update.edit())
    # The builder never mutates its input.
    assert project.get_asset("asset-1").validation.state is (
        MediaValidationState.FULL_SCAN_PENDING
    )
    assert project.timeline.tracks[0].items[0].timeline_range.duration == Time(4, 30)


def test_commit_rejects_the_incompatible_candidate_without_side_effects() -> None:
    project = _incompatible_project()
    _, session = stage_session(project=project)
    before = session.observe()
    update = _verified_update(session.observe().project)
    result = session.editing.execute(update.request(before.editing.version))
    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history.entry_count == before.editing.history.entry_count
    assert after.project.get_asset("asset-1") == before.project.get_asset("asset-1")
    assert after.project.timeline.tracks[0].items[0] == (
        before.project.timeline.tracks[0].items[0]
    )
