from __future__ import annotations

import os
from pathlib import Path
import shutil
from threading import Event

import pytest


def _local_target(path: Path):
    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor

    return LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX,
        str(path.resolve()).replace("\\", "/"),
    )


def _observe(owner, *, asset_id: str, target, scope):
    from movix.media import (
        MediaLocationObservation,
        MediaObservationBatchRequest,
        MediaObservationRequest,
        MediaObservationBatchDelivery,
        MediaUriKind,
    )

    location = MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )
    request = MediaObservationRequest(asset_id, target, location, scope)
    completed = Event()
    deliveries: list[MediaObservationBatchDelivery] = []

    def receive(delivery: MediaObservationBatchDelivery) -> None:
        deliveries.append(delivery)
        completed.set()

    owner.subscribe_batch(
        MediaObservationBatchRequest((request,)),
        receive,
    )
    if not completed.wait(30):
        raise AssertionError("timed out waiting for real media observation")
    return deliveries[0]


def test_same_disk_move_is_accepted_by_strict_relink(tmp_path: Path) -> None:
    pytest.importorskip("av")

    from movix.app import evaluate_media_relink_candidate
    from movix.core import (
        ContainerStreamBinding,
        StreamKind,
        VideoStream,
    )
    from movix.media import (
        AssetObservedMedia,
        MediaBaselineChanged,
        MediaBaselineMismatchCode,
        MediaObservationOwner,
        MediaObservationScope,
    )

    fixture = Path("tests/fixtures/media/video_only.mp4").resolve()
    if not fixture.is_file():
        pytest.skip("video_only.mp4 fixture is unavailable")
    original_path = tmp_path / "copied-original.mp4"
    moved_path = tmp_path / "same-disk" / "copied-moved.mp4"
    moved_path.parent.mkdir()
    shutil.copy2(fixture, original_path)
    original_target = _local_target(original_path)
    moved_target = _local_target(moved_path)
    scope = MediaObservationScope(
        "relink-real-tab",
        "relink-real-session",
        "relink-real-runtime",
        0,
        "relink-real-project",
        0,
        "relink-real-source",
        0,
    )
    owner = MediaObservationOwner(max_workers=1)
    try:
        first_delivery = _observe(
            owner,
            asset_id="asset-real-relink",
            target=original_target,
            scope=scope,
        )
        assert first_delivery.lifecycle.value == "ready"
        first_observation = first_delivery.members[0].result
        assert isinstance(first_observation, AssetObservedMedia)
        signature = first_observation.revision_signature
        physical = signature.physical_streams[0]
        assert physical.kind is StreamKind.VIDEO
        from tests.core.support import make_empty_project

        project = make_empty_project(
            name="Real Relink Project",
            project_id=scope.project_id,
        )
        project.add_asset(
            asset_id="asset-real-relink",
            name="Copied fixture",
            semantic_media_target=original_target,
            expected_media_baseline=signature,
            streams=(
                VideoStream(
                    id="asset-real-video",
                    duration=physical.duration,
                    frame_rate=physical.frame_rate,
                    frame_rate_mode=physical.frame_rate_mode,
                    display_transform=physical.display_transform,
                    binding=ContainerStreamBinding(
                        physical.container_stream_index,
                        physical.kind,
                        physical.format_stream_id,
                    ),
                ),
            ),
        )
        shutil.move(original_path, moved_path)
        moved_delivery = _observe(
            owner,
            asset_id="asset-real-relink",
            target=moved_target,
            scope=scope,
        )
        assert moved_delivery.lifecycle.value == "ready"
        moved_observation = moved_delivery.members[0].result
        assert isinstance(moved_observation, AssetObservedMedia)
        check = evaluate_media_relink_candidate(
            project,
            asset_id="asset-real-relink",
            candidate_target=moved_target,
            delivery=moved_delivery,
            expected_scope=scope,
        )
        assert check.accepted
        assert not check.no_op
        assert isinstance(check.comparison, MediaBaselineChanged)
        assert check.comparison.mismatches == (
            MediaBaselineMismatchCode.LOCATION_EXPECTATION_CHANGED,
        )
    finally:
        owner.close()
