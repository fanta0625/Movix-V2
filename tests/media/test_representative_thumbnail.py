from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from threading import Event
import importlib.util

import pytest

from movix.core import (
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    Time,
)
from movix.media import (
    CadenceProbeMode,
    MediaLocationObservation,
    MediaObservationScope,
    MediaUriKind,
    RepresentativeThumbnailLifecycle,
    RepresentativeThumbnailOwner,
    RepresentativeThumbnailRequest,
    RepresentativeThumbnailState,
    import_probed_asset,
    observe_media_target,
    probe_local_media,
)

from tests.core.support import make_empty_project


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("av") is None,
    reason="PyAV is not installed; run python -m pip install -e \".[media]\"",
)


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _request_for_fixture(
    filename: str,
    container_stream_index: int,
    *,
    asset_id: str = "asset-1",
) -> RepresentativeThumbnailRequest:
    path = (MEDIA_ROOT / filename).resolve()
    target = LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS,
        str(path).replace("\\", "/"),
    )
    probe = probe_local_media(
        path,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    project = make_empty_project(name="Thumbnail", project_id="project-1")
    confirmed_stream_ids = (f"video-stream-{container_stream_index}",)
    asset = import_probed_asset(
        project,
        probe,
        asset_id=asset_id,
        name="Thumbnail Asset",
        semantic_media_target=target,
        confirmed_stream_ids=confirmed_stream_ids,
    )
    stream = next(
        value
        for value in asset.streams
        if value.binding is not None
        and value.binding.container_stream_index == container_stream_index
    )
    observation = observe_media_target(
        asset.id,
        target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    scope = MediaObservationScope(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project_id=project.id,
        project_revision=0,
        source_context_id="source-1",
        source_context_revision=0,
    )
    return RepresentativeThumbnailRequest(
        scope=scope,
        asset_id=asset.id,
        stream_id=stream.id,
        target=target,
        binding=stream.binding,
        media_revision=1,
        revision_signature=observation.revision_signature,
        source_time=stream.presentation_offset,
        presentation_offset=stream.presentation_offset,
        display_transform=stream.display_transform,
        display_width_pixels=72,
        display_height_pixels=48,
        implementation_revision=1,
    )


def _await_delivery(owner, request):
    completed = Event()
    deliveries = []
    subscription = owner.subscribe(
        request,
        lambda delivery: (deliveries.append(delivery), completed.set()),
    )
    assert completed.wait(10), "thumbnail delivery did not complete"
    assert deliveries
    return subscription, deliveries[0]


def test_real_multistream_thumbnail_uses_exact_confirmed_global_index() -> None:
    owner = RepresentativeThumbnailOwner()
    try:
        first_request = _request_for_fixture("av_multistream.mp4", 0)
        second_request = _request_for_fixture("av_multistream.mp4", 2)
        _, first = _await_delivery(owner, first_request)
        _, second = _await_delivery(owner, second_request)

        assert first.lifecycle is RepresentativeThumbnailLifecycle.READY
        assert second.lifecycle is RepresentativeThumbnailLifecycle.READY
        assert first.result.state is RepresentativeThumbnailState.READY
        assert second.result.state is RepresentativeThumbnailState.READY
        assert first.result.artifact is not None
        assert second.result.artifact is not None
        assert first.result.artifact.binding.container_stream_index == 0
        assert second.result.artifact.binding.container_stream_index == 2
        assert (
            first.result.artifact.rgb_bytes[:3]
            != second.result.artifact.rgb_bytes[:3]
        )
    finally:
        owner.close()


def test_real_rotation_thumbnail_applies_transform() -> None:
    request = _request_for_fixture("video_rotated.mp4", 0)
    owner = RepresentativeThumbnailOwner()
    try:
        _, delivery = _await_delivery(owner, request)
        artifact = delivery.result.artifact
        assert delivery.result.state is RepresentativeThumbnailState.READY
        assert artifact is not None
        assert artifact.width_pixels < artifact.height_pixels
        assert artifact.width_pixels * artifact.height_pixels * 3 == len(
            artifact.rgb_bytes
        )
        assert any(artifact.rgb_bytes)
        assert artifact.source_presentation_time == Time.zero()
    finally:
        owner.close()


def test_real_vfr_thumbnail_keeps_exact_presentation_time() -> None:
    request = _request_for_fixture("video_vfr.mp4", 0)
    owner = RepresentativeThumbnailOwner()
    try:
        _, delivery = _await_delivery(owner, request)
        artifact = delivery.result.artifact
        assert delivery.result.state is RepresentativeThumbnailState.READY
        assert artifact is not None
        assert artifact.source_presentation_time == Time.zero()
        assert not hasattr(artifact, "source_frame")
    finally:
        owner.close()


def test_thumbnail_owner_cache_is_bounded_and_reuses_exact_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.representative_thumbnail as thumbnail_module

    request = _request_for_fixture("video_only.mp4", 0)
    original = thumbnail_module._decode_representative_thumbnail
    calls = 0

    def counted_decode(request_value, cancel_event):
        nonlocal calls
        calls += 1
        return original(request_value, cancel_event)

    monkeypatch.setattr(
        thumbnail_module,
        "_decode_representative_thumbnail",
        counted_decode,
    )
    owner = RepresentativeThumbnailOwner(max_cache_entries=1)
    try:
        _, first = _await_delivery(owner, request)
        _, second = _await_delivery(owner, request)
        assert first.result.state is RepresentativeThumbnailState.READY
        assert second.result.state is RepresentativeThumbnailState.READY
        assert calls == 1
        assert owner.cache_size == 1
        revision_request = replace(request, media_revision=2)
        _, revised = _await_delivery(owner, revision_request)
        assert revised.result.state is RepresentativeThumbnailState.READY
        assert revised.result.artifact is not None
        assert revised.result.artifact.media_revision == 2
        assert calls == 2
        assert owner.cache_size == 1
    finally:
        owner.close()


def test_thumbnail_owner_keeps_a_and_b_tab_scope_in_result_identity() -> None:
    request_a = _request_for_fixture("video_only.mp4", 0, asset_id="asset-a")
    request_b = replace(
        request_a,
        asset_id="asset-b",
        scope=replace(
            request_a.scope,
            tab_id="tab-b",
            session_id="session-b",
            runtime_id="runtime-b",
            source_context_id="source-b",
        ),
    )
    owner = RepresentativeThumbnailOwner(max_workers=2)
    completed = {request_a: Event(), request_b: Event()}
    deliveries = []

    def receive(delivery) -> None:
        deliveries.append(delivery)
        completed[delivery.request].set()

    try:
        owner.subscribe(request_a, receive)
        owner.subscribe(request_b, receive)
        assert completed[request_a].wait(10)
        assert completed[request_b].wait(10)
        assert {delivery.request.scope.tab_id for delivery in deliveries} == {
            "tab-1",
            "tab-b",
        }
        assert {
            delivery.result.artifact.asset_id for delivery in deliveries
        } == {
            "asset-a",
            "asset-b",
        }
    finally:
        owner.close()


def test_thumbnail_owner_close_scope_releases_pending_work_without_late_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.representative_thumbnail as thumbnail_module

    request = _request_for_fixture("video_only.mp4", 0)
    started = Event()
    release = Event()
    original = thumbnail_module._decode_representative_thumbnail

    def blocked_decode(request_value, cancel_event):
        started.set()
        while not cancel_event.is_set() and not release.is_set():
            release.wait(0.01)
        if cancel_event.is_set():
            raise thumbnail_module._ThumbnailDecodeCancelled()
        return original(request_value, cancel_event)

    monkeypatch.setattr(
        thumbnail_module,
        "_decode_representative_thumbnail",
        blocked_decode,
    )
    owner = RepresentativeThumbnailOwner()
    deliveries = []
    try:
        owner.subscribe(request, deliveries.append)
        assert started.wait(10)
        assert owner.close_scope(request.scope) == 1
        assert (
            deliveries[-1].result.state
            is RepresentativeThumbnailState.CLOSED
        )
        release.set()
        for _ in range(50):
            if owner.active_work_count == 0:
                break
            release.wait(0.01)
        assert owner.active_subscription_count == 0
        assert all(
            delivery.result.state is not RepresentativeThumbnailState.READY
            for delivery in deliveries
        )
    finally:
        release.set()
        owner.close()


def test_thumbnail_owner_reports_media_revision_change_without_old_artifact(
    tmp_path: Path,
) -> None:
    source = MEDIA_ROOT / "video_only.mp4"
    copied = tmp_path / source.name
    copied.write_bytes(source.read_bytes())
    request = _request_for_fixture("video_only.mp4", 0)
    request = RepresentativeThumbnailRequest(
        scope=request.scope,
        asset_id=request.asset_id,
        stream_id=request.stream_id,
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            str(copied.resolve()).replace("\\", "/"),
        ),
        binding=request.binding,
        media_revision=request.media_revision,
        revision_signature=request.revision_signature,
        source_time=request.source_time,
        presentation_offset=request.presentation_offset,
        display_transform=request.display_transform,
        display_width_pixels=request.display_width_pixels,
        display_height_pixels=request.display_height_pixels,
        implementation_revision=request.implementation_revision,
    )
    copied.write_bytes(copied.read_bytes() + b"changed")
    owner = RepresentativeThumbnailOwner()
    try:
        _, delivery = _await_delivery(owner, request)
        assert delivery.lifecycle is RepresentativeThumbnailLifecycle.FAILED
        assert delivery.result.state is RepresentativeThumbnailState.CHANGED
        assert delivery.result.artifact is None
    finally:
        owner.close()


def test_thumbnail_cancel_releases_subscription_and_rejects_late_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.representative_thumbnail as thumbnail_module

    request = _request_for_fixture("video_only.mp4", 0)
    started = Event()
    release = Event()
    original = thumbnail_module._decode_representative_thumbnail

    def blocked_decode(request_value, cancel_event):
        started.set()
        while not cancel_event.is_set() and not release.is_set():
            release.wait(0.01)
        if cancel_event.is_set():
            raise thumbnail_module._ThumbnailDecodeCancelled()
        return original(request_value, cancel_event)

    monkeypatch.setattr(
        thumbnail_module,
        "_decode_representative_thumbnail",
        blocked_decode,
    )
    owner = RepresentativeThumbnailOwner()
    deliveries = []
    try:
        subscription = owner.subscribe(request, deliveries.append)
        assert started.wait(10)
        assert owner.cancel(subscription)
        assert (
            deliveries[-1].result.state
            is RepresentativeThumbnailState.CANCELLED
        )
        release.set()
        for _ in range(50):
            if owner.active_work_count == 0:
                break
            release.wait(0.01)
        assert owner.active_subscription_count == 0
        assert all(
            delivery.result.state is not RepresentativeThumbnailState.READY
            for delivery in deliveries
        )
    finally:
        release.set()
        owner.close()
