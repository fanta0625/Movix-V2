from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from threading import Event
import importlib.util
import time

import pytest

from movix.core import Time
from movix.media import (
    CadenceProbeMode,
    MediaLocationObservation,
    MediaObservationScope,
    MediaSampleLifecycle,
    MediaSampleState,
    MediaUriKind,
    TimelineFilmstripOwner,
    TimelineFilmstripSampleIdentity,
    TimelineFilmstripSamplePriority,
    TimelineFilmstripSampleRequest,
    import_probed_asset,
    observe_media_target,
    probe_local_media,
)

from tests.core.support import local_media_target, make_empty_project


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("av") is None,
    reason="PyAV is not installed; run python -m pip install -e \".[media]\"",
)


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"
_FIXTURE_25FPS = (MEDIA_ROOT / "preview_25fps.mp4").resolve()


def _identity_for_fixture(
    filename: str,
    container_stream_index: int,
    *,
    source_time: Time = Time.zero(),
    asset_id: str = "asset-filmstrip",
    width_pixels: int = 24,
    height_pixels: int = 16,
) -> TimelineFilmstripSampleIdentity:
    return _identity_for_path(
        (MEDIA_ROOT / filename).resolve(),
        container_stream_index,
        source_time=source_time,
        asset_id=asset_id,
        width_pixels=width_pixels,
        height_pixels=height_pixels,
    )


def _identity_for_path(
    path: Path,
    container_stream_index: int,
    *,
    source_time: Time = Time.zero(),
    asset_id: str = "asset-filmstrip",
    width_pixels: int = 24,
    height_pixels: int = 16,
) -> TimelineFilmstripSampleIdentity:
    target = local_media_target(str(path))
    probe = probe_local_media(
        path,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    project = make_empty_project(name="Filmstrip", project_id="project-1")
    confirmed_stream_ids = (f"video-stream-{container_stream_index}",)
    asset = import_probed_asset(
        project,
        probe,
        asset_id=asset_id,
        name="Filmstrip Asset",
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
    return TimelineFilmstripSampleIdentity(
        asset_id=asset.id,
        stream_id=stream.id,
        target=target,
        binding=stream.binding,
        media_revision=1,
        revision_signature=observation.revision_signature,
        source_presentation_time=source_time,
        presentation_offset=stream.presentation_offset,
        display_transform=stream.display_transform,
        display_width_pixels=width_pixels,
        display_height_pixels=height_pixels,
        implementation_revision=1,
    )


def _close_filmstrip_owner(owner) -> None:
    """Close an owner and join its worker pool so no test leaves a
    bounded worker thread running into the next test."""

    owner.close()
    owner._executor.shutdown(wait=True)


def _scope(name: str = "tab-1") -> MediaObservationScope:
    return MediaObservationScope(
        tab_id=name,
        session_id=f"session-{name}",
        runtime_id=f"runtime-{name}",
        runtime_generation=1,
        project_id="project-1",
        project_revision=0,
        source_context_id=f"source-{name}",
        source_context_revision=0,
    )


def _request(
    identity: TimelineFilmstripSampleIdentity,
    *,
    scope: MediaObservationScope | None = None,
    generation: int = 1,
    progressive: bool = False,
    priority: TimelineFilmstripSamplePriority = (
        TimelineFilmstripSamplePriority.VISIBLE
    ),
) -> TimelineFilmstripSampleRequest:
    return TimelineFilmstripSampleRequest(
        scope=scope or _scope(),
        generation=generation,
        identity=identity,
        priority=priority,
        progressive=progressive,
    )


def _await_samples(owner, requests, *, timeout: float = 15.0):
    completed = Event()
    deliveries: dict[str, object] = {}
    subscriptions = owner.subscribe_batch(
        tuple(requests),
        lambda delivery: (
            deliveries.__setitem__(
                delivery.request.identity.source_presentation_time,
                delivery,
            ),
            completed.set()
            if len(deliveries) == len(requests)
            else None,
        ),
    )
    deadline = time.monotonic() + timeout
    while len(deliveries) < len(requests) and time.monotonic() < deadline:
        completed.wait(0.02)
    assert len(deliveries) == len(requests), "filmstrip samples did not complete"
    return subscriptions, deliveries


def test_keyframe_preview_restores_exact_sampling() -> None:
    from movix.media._frame_sampling import VideoSampleDecoder

    identity = _identity_for_fixture(
        "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
    )
    with VideoSampleDecoder(identity.source, cancel_event=Event()) as decoder:
        original_policy = decoder._stream.codec_context.skip_frame
        preview = decoder.decode_keyframe_preview(
            identity.source_presentation_time
        )
        assert preview.source_presentation_time >= Time.zero()
        assert decoder._stream.codec_context.skip_frame == original_policy
        actual = decoder.decode_at(identity.source_presentation_time)
    with VideoSampleDecoder(identity.source, cancel_event=Event()) as decoder:
        expected = decoder.decode_at(identity.source_presentation_time)
    assert actual == expected


def test_progressive_viewport_fills_before_refinement_and_caches_only_exact(
    monkeypatch,
) -> None:
    import movix.media.timeline_filmstrip as implementation

    entered_preview = Event()
    release_preview = Event()
    entered_exact = Event()
    release_exact = Event()
    complete = Event()
    original = implementation.VideoSampleDecoder

    class GatedDecoder(original):
        def decode_keyframe_preview(self, source_time):
            entered_preview.set()
            assert release_preview.wait(10)
            return super().decode_keyframe_preview(source_time)

        def decode_at(self, source_time):
            entered_exact.set()
            assert release_exact.wait(10)
            return super().decode_at(source_time)

    monkeypatch.setattr(implementation, "VideoSampleDecoder", GatedDecoder)
    base = _identity_for_fixture(
        "av_cfr_offset.mp4", 0, source_time=Time.zero()
    )
    requests = tuple(
        _request(
            replace(base, source_presentation_time=Time(index, 10)),
            progressive=True,
            priority=(TimelineFilmstripSamplePriority.INTERACTIVE if index == 0
                      else TimelineFilmstripSamplePriority.VISIBLE),
        )
        for index in range(3)
    )
    deliveries = []

    def accept(delivery):
        deliveries.append(delivery)
        if sum(item.lifecycle is MediaSampleLifecycle.READY
               for item in deliveries) == 3:
            complete.set()

    owner = TimelineFilmstripOwner()
    try:
        subscriptions = owner.subscribe_batch(requests, accept)
        assert entered_preview.wait(10)
        release_preview.set()
        assert entered_exact.wait(10)
        assert len(deliveries) == 3
        assert all(item.lifecycle is MediaSampleLifecycle.PENDING
                   and item.result.artifact.is_preview for item in deliveries)
        assert not owner._cache
        for subscription in subscriptions:
            assert owner.observe(subscription).result.artifact.is_preview
        late = []
        late_subscription = owner.subscribe_batch(
            (requests[0],), late.append
        )[0]
        assert late[0].result.artifact.is_preview
        assert owner.observe(late_subscription).result.artifact.is_preview
        release_exact.set()
        assert complete.wait(10)
        owner._executor.shutdown(wait=True)
        assert len(late) == 2
        assert late[-1].lifecycle is MediaSampleLifecycle.READY
        assert all(
            not artifact.is_preview for artifact in owner._cache.values()
        )
        finals = [item for item in deliveries
                  if item.lifecycle is MediaSampleLifecycle.READY]
        for delivery in finals:
            with original(delivery.request.identity.source,
                          cancel_event=Event()) as decoder:
                sample = decoder.decode_at(
                    delivery.request.identity.source_presentation_time
                )
                expected = owner._build_artifact(
                    delivery.request.identity,
                    sample,
                    decoder,
                    delivery.result.artifact.decode_source,
                )
            assert delivery.result.artifact == expected
    finally:
        release_preview.set()
        release_exact.set()
        _close_filmstrip_owner(owner)


@pytest.mark.parametrize("termination", ["cancel", "mark_stale", "close"])
def test_progressive_preview_revocation_suppresses_late_refinement(
    monkeypatch, termination,
) -> None:
    import movix.media.timeline_filmstrip as implementation

    entered = Event()
    release = Event()
    original = implementation.VideoSampleDecoder

    class GatedDecoder(original):
        def decode_at(self, source_time):
            entered.set()
            assert release.wait(10)
            return super().decode_at(source_time)

    monkeypatch.setattr(implementation, "VideoSampleDecoder", GatedDecoder)
    request = _request(_identity_for_fixture(
        "av_cfr_offset.mp4", 0, source_time=Time(1, 5)), progressive=True)
    owner = TimelineFilmstripOwner()
    deliveries = []
    try:
        subscription = owner.subscribe_batch((request,), deliveries.append)[0]
        assert entered.wait(10)
        assert deliveries[0].result.artifact.is_preview
        if termination == "close":
            owner.close()
        else:
            assert getattr(owner, termination)(subscription)
        release.set()
        owner._executor.shutdown(wait=True)
        assert len(deliveries) == 2
        assert deliveries[-1].lifecycle in {
            MediaSampleLifecycle.CANCELLED, MediaSampleLifecycle.STALE,
            MediaSampleLifecycle.CLOSED,
        }
        assert not owner._cache
        assert owner.active_work_count == 0
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_real_filmstrip_samples_exact_requested_times() -> None:
    owner = TimelineFilmstripOwner()
    try:
        early = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time.zero()
        )
        later = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
        )
        _, deliveries = _await_samples(
            owner,
            (_request(early), _request(later)),
        )
        early_delivery = deliveries[Time.zero()]
        later_delivery = deliveries[Time(1, 5)]
        assert early_delivery.lifecycle is MediaSampleLifecycle.READY
        assert later_delivery.lifecycle is MediaSampleLifecycle.READY
        early_artifact = early_delivery.result.artifact
        later_artifact = later_delivery.result.artifact
        assert early_artifact is not None and later_artifact is not None
        assert early_artifact.source_presentation_time == Time.zero()
        # The returned frame is the one actually covering the request; it is
        # never silently moved to a nearby keyframe or GOP start.
        assert later_artifact.source_presentation_time <= Time(1, 5)
        assert later_artifact.source_presentation_time > Time.zero()
        assert early_artifact.rgb_bytes != later_artifact.rgb_bytes
        assert owner.active_subscription_count == 0
    finally:
        _close_filmstrip_owner(owner)


def test_batch_and_independent_sampling_select_the_same_frames() -> None:
    times = (Time.zero(), Time(1, 5), Time(2, 5))
    batch_owner = TimelineFilmstripOwner()
    single_owner = TimelineFilmstripOwner()
    try:
        identities = [
            _identity_for_fixture(
                "av_cfr_offset.mp4", 0, source_time=value
            )
            for value in times
        ]
        _, batch_deliveries = _await_samples(
            batch_owner,
            tuple(_request(identity) for identity in identities),
        )
        for identity in identities:
            request = _request(identity, scope=_scope(f"single-{identity.source_presentation_time.to_fraction()}"))
            _, single_deliveries = _await_samples(single_owner, (request,))
            delivery = single_deliveries[identity.source_presentation_time]
            batch = batch_deliveries[identity.source_presentation_time]
            assert batch.result.artifact is not None
            assert delivery.result.artifact is not None
            assert (
                batch.result.artifact.rgb_bytes
                == delivery.result.artifact.rgb_bytes
            )
            assert (
                batch.result.artifact.source_presentation_time
                == delivery.result.artifact.source_presentation_time
            )
    finally:
        batch_owner.close()
        single_owner.close()


def test_identity_cache_is_reused_across_scopes_without_second_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.media._frame_sampling import VideoSampleDecoder

    instances = 0

    class CountingDecoder(VideoSampleDecoder):
        def __init__(self, *args, **kwargs) -> None:
            nonlocal instances
            instances += 1
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(
        filmstrip_module, "VideoSampleDecoder", CountingDecoder
    )
    owner = TimelineFilmstripOwner(max_cache_entries=8)
    try:
        identity = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
        )
        _await_samples(owner, (_request(identity, scope=_scope("tab-a")),))
        assert instances == 1
        assert owner.cache_size == 1
        _, deliveries = _await_samples(
            owner,
            (_request(identity, scope=_scope("tab-b")),),
        )
        assert deliveries[Time(1, 5)].lifecycle is MediaSampleLifecycle.READY
        assert instances == 1
    finally:
        _close_filmstrip_owner(owner)


def test_cache_byte_budget_evicts_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    owner = TimelineFilmstripOwner(
        max_cache_entries=16,
        max_cache_bytes=32 * 16 * 3,
    )
    try:
        for index in range(6):
            identity = _identity_for_fixture(
                "av_cfr_offset.mp4",
                0,
                source_time=Time(index, 5),
                width_pixels=32,
                height_pixels=16,
            )
            _await_samples(owner, (_request(identity),))
        assert owner.cache_bytes <= owner.cache_byte_capacity
        assert owner.cache_size <= owner.cache_capacity
    finally:
        _close_filmstrip_owner(owner)


def test_vfr_keeps_exact_presentation_time() -> None:
    owner = TimelineFilmstripOwner()
    try:
        identity = _identity_for_fixture(
            "video_vfr.mp4", 0, source_time=Time.zero()
        )
        _, deliveries = _await_samples(owner, (_request(identity),))
        artifact = deliveries[Time.zero()].result.artifact
        assert artifact is not None
        assert artifact.source_presentation_time == Time.zero()
        assert not hasattr(artifact, "source_frame")
    finally:
        _close_filmstrip_owner(owner)


def test_rotation_applies_display_transform_to_filmstrip() -> None:
    owner = TimelineFilmstripOwner()
    try:
        identity = _identity_for_fixture(
            "video_rotated.mp4",
            0,
            source_time=Time.zero(),
            width_pixels=20,
            height_pixels=20,
        )
        _, deliveries = _await_samples(owner, (_request(identity),))
        artifact = deliveries[Time.zero()].result.artifact
        assert artifact is not None
        assert artifact.width_pixels * artifact.height_pixels * 3 == len(
            artifact.rgb_bytes
        )
    finally:
        _close_filmstrip_owner(owner)


def test_media_revision_change_reports_changed_without_pixels(
    tmp_path: Path,
) -> None:
    source = MEDIA_ROOT / "video_only.mp4"
    copied = tmp_path / source.name
    copied.write_bytes(source.read_bytes())
    identity = _identity_for_fixture(
        "video_only.mp4", 0, source_time=Time.zero()
    )
    identity = replace(
        identity,
        target=local_media_target(str(copied.resolve())),
    )
    copied.write_bytes(copied.read_bytes() + b"changed")
    owner = TimelineFilmstripOwner()
    try:
        _, deliveries = _await_samples(owner, (_request(identity),))
        delivery = deliveries[Time.zero()]
        assert delivery.lifecycle is MediaSampleLifecycle.FAILED
        assert delivery.result.state is MediaSampleState.CHANGED
        assert delivery.result.artifact is None
    finally:
        _close_filmstrip_owner(owner)


def test_close_scope_drops_pending_work_without_late_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.media._frame_sampling import VideoSampleDecoder

    started = Event()
    release = Event()

    class BlockingDecoder(VideoSampleDecoder):
        def decode_at(self, source_time):
            started.set()
            while not self.cancel_event.is_set() and not release.is_set():
                release.wait(0.01)
            return super().decode_at(source_time)

    monkeypatch.setattr(
        filmstrip_module, "VideoSampleDecoder", BlockingDecoder
    )
    owner = TimelineFilmstripOwner()
    deliveries: list[object] = []
    scope = _scope("tab-scope")
    try:
        identity = _identity_for_fixture(
            "video_only.mp4", 0, source_time=Time.zero()
        )
        owner.subscribe_batch((_request(identity, scope=scope),), deliveries.append)
        assert started.wait(10)
        assert owner.close_scope(scope) == 1
        assert deliveries[-1].result.state is MediaSampleState.CLOSED
        release.set()
        for _ in range(100):
            if owner.active_work_count == 0:
                break
            time.sleep(0.02)
        assert owner.active_subscription_count == 0
        assert all(
            delivery.result.state is not MediaSampleState.READY
            for delivery in deliveries
        )
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_cancelled_subscription_rejects_late_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.media._frame_sampling import VideoSampleDecoder

    started = Event()
    release = Event()

    class BlockingDecoder(VideoSampleDecoder):
        def decode_at(self, source_time):
            started.set()
            while not self.cancel_event.is_set() and not release.is_set():
                release.wait(0.01)
            return super().decode_at(source_time)

    monkeypatch.setattr(
        filmstrip_module, "VideoSampleDecoder", BlockingDecoder
    )
    owner = TimelineFilmstripOwner()
    deliveries: list[object] = []
    try:
        identity = _identity_for_fixture(
            "video_only.mp4", 0, source_time=Time.zero()
        )
        subscription = owner.subscribe(_request(identity), deliveries.append)
        assert started.wait(10)
        assert owner.cancel(subscription)
        assert deliveries[-1].result.state is MediaSampleState.CANCELLED
        release.set()
        for _ in range(100):
            if owner.active_work_count == 0:
                break
            time.sleep(0.02)
        assert owner.active_subscription_count == 0
        assert all(
            delivery.result.state is not MediaSampleState.READY
            for delivery in deliveries
        )
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_owner_rejects_invalid_identity_and_requests() -> None:
    owner = TimelineFilmstripOwner()
    try:
        identity = _identity_for_fixture(
            "video_only.mp4", 0, source_time=Time.zero()
        )
        with pytest.raises(ValueError):
            replace(identity, media_revision=-1)
        with pytest.raises(ValueError):
            replace(identity, display_width_pixels=0)
        with pytest.raises(ValueError):
            replace(identity, source_presentation_time=Time(-1, 1))
        with pytest.raises(TypeError):
            TimelineFilmstripSampleRequest(
                scope="tab-1",  # type: ignore[arg-type]
                generation=1,
                identity=identity,
            )
        with pytest.raises(ValueError):
            owner.subscribe_batch((), lambda delivery: None)
    finally:
        _close_filmstrip_owner(owner)


def _blocking_decoder_class(started, release, block_call=1):
    from movix.media._frame_sampling import VideoSampleDecoder

    state = {"calls": 0}

    class BlockingDecoder(VideoSampleDecoder):
        def decode_at(self, source_time):
            state["calls"] += 1
            if state["calls"] == block_call:
                started.set()
                while not self.cancel_event.is_set() and not release.is_set():
                    release.wait(0.01)
            return super().decode_at(source_time)

    return BlockingDecoder


def test_cancelled_queued_work_can_be_requested_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module

    started = Event()
    release = Event()
    monkeypatch.setattr(
        filmstrip_module,
        "VideoSampleDecoder",
        _blocking_decoder_class(started, release),
    )
    owner = TimelineFilmstripOwner(max_workers=1)
    try:
        first = _identity_for_fixture("video_only.mp4", 0)
        second = _identity_for_fixture("av_cfr_offset.mp4", 0)
        owner.subscribe(_request(first, scope=_scope("first")), lambda _d: None)
        assert started.wait(10)
        cancelled_deliveries: list[object] = []
        subscription = owner.subscribe(
            _request(second, scope=_scope("second")),
            cancelled_deliveries.append,
        )
        assert owner.active_work_count == 2
        assert owner.cancel(subscription)
        assert (
            cancelled_deliveries[-1].result.state
            is MediaSampleState.CANCELLED
        )
        # A fresh request must not attach to the cancelled, never-run work.
        redelivered: list[object] = []
        completed = Event()
        owner.subscribe(
            _request(second, scope=_scope("retry")),
            lambda delivery: (redelivered.append(delivery), completed.set()),
        )
        release.set()
        assert completed.wait(15), "re-requested sample never completed"
        assert redelivered[-1].lifecycle is MediaSampleLifecycle.READY
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_subscribe_batch_preserves_request_order_with_mixed_cache() -> None:
    owner = TimelineFilmstripOwner()
    try:
        cached = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
        )
        uncached = _identity_for_fixture("video_only.mp4", 0)
        _await_samples(owner, (_request(cached),))
        requests = (_request(uncached), _request(cached))
        deliveries: list[object] = []
        subscriptions = owner.subscribe_batch(
            requests, deliveries.append
        )
        assert [item.request.identity for item in subscriptions] == [
            request.identity for request in requests
        ]
        deadline = time.monotonic() + 15
        while len(deliveries) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(deliveries) == 2
        assert {item.request.identity for item in deliveries} == {
            request.identity for request in requests
        }
        assert all(
            item.lifecycle is MediaSampleLifecycle.READY
            for item in deliveries
        )
    finally:
        _close_filmstrip_owner(owner)


def test_subscribe_batch_binds_each_subscription_to_its_own_stream() -> None:
    owner = TimelineFilmstripOwner(max_workers=2)
    try:
        first = _identity_for_fixture("av_multistream.mp4", 0)
        second = _identity_for_fixture("av_multistream.mp4", 2)
        requests = (_request(first), _request(second))
        deliveries: list[object] = []
        subscriptions = owner.subscribe_batch(requests, deliveries.append)
        assert [
            item.request.identity.binding.container_stream_index
            for item in subscriptions
        ] == [0, 2]
        deadline = time.monotonic() + 15
        while len(deliveries) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(deliveries) == 2
        by_binding = {
            item.request.identity.binding.container_stream_index: item
            for item in deliveries
        }
        assert set(by_binding) == {0, 2}
        assert all(
            item.result.artifact is not None
            and item.result.artifact.identity
            == item.request.identity
            for item in deliveries
        )
    finally:
        _close_filmstrip_owner(owner)


def test_cache_hit_is_invalidated_when_the_file_changes(
    tmp_path: Path,
) -> None:
    source = MEDIA_ROOT / "video_only.mp4"
    copied = tmp_path / "copy.mp4"
    copied.write_bytes(source.read_bytes())
    identity = _identity_for_path(copied, 0)
    owner = TimelineFilmstripOwner()
    try:
        _, deliveries = _await_samples(owner, (_request(identity),))
        assert deliveries[Time.zero()].lifecycle is MediaSampleLifecycle.READY
        assert owner.cache_size == 1
        copied.write_bytes(copied.read_bytes() + b"changed")
        _, second = _await_samples(owner, (_request(identity),))
        delivery = second[Time.zero()]
        assert delivery.lifecycle is MediaSampleLifecycle.FAILED
        assert delivery.result.state is MediaSampleState.CHANGED
        assert delivery.result.artifact is None
        assert owner.cache_size == 0
        assert owner.cache_bytes == 0
    finally:
        _close_filmstrip_owner(owner)


def test_revision_change_during_decode_is_not_published(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media._frame_sampling import VideoSampleDecoder
    from movix.media.errors import _media_error

    def changed(self):
        raise _media_error(
            "media_revision_changed",
            "media changed during filmstrip decode",
        )

    monkeypatch.setattr(
        VideoSampleDecoder, "ensure_revision_current", changed
    )
    owner = TimelineFilmstripOwner()
    try:
        identity = _identity_for_fixture("video_only.mp4", 0)
        _, deliveries = _await_samples(owner, (_request(identity),))
        delivery = deliveries[Time.zero()]
        assert delivery.lifecycle is MediaSampleLifecycle.FAILED
        assert delivery.result.state is MediaSampleState.CHANGED
        assert delivery.result.artifact is None
        assert owner.cache_size == 0
    finally:
        _close_filmstrip_owner(owner)


def test_cache_drops_an_entry_larger_than_the_byte_budget() -> None:
    owner = TimelineFilmstripOwner(max_cache_bytes=1)
    try:
        identity = _identity_for_fixture("video_only.mp4", 0)
        _, deliveries = _await_samples(owner, (_request(identity),))
        assert deliveries[Time.zero()].lifecycle is MediaSampleLifecycle.READY
        assert owner.cache_size == 0
        assert owner.cache_bytes == 0
    finally:
        _close_filmstrip_owner(owner)


def test_pending_work_capacity_backpressures_and_allows_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module

    started = Event()
    release = Event()
    monkeypatch.setattr(
        filmstrip_module,
        "VideoSampleDecoder",
        _blocking_decoder_class(started, release),
    )
    owner = TimelineFilmstripOwner(max_workers=1, max_pending_works=1)
    try:
        first = _identity_for_fixture("video_only.mp4", 0)
        second = _identity_for_fixture("av_cfr_offset.mp4", 0)
        owner.subscribe(_request(first, scope=_scope("busy")), lambda _d: None)
        assert started.wait(10)
        overflow: list[object] = []
        owner.subscribe(
            _request(second, scope=_scope("overflow")), overflow.append
        )
        assert overflow
        assert overflow[-1].lifecycle is MediaSampleLifecycle.FAILED
        assert (
            overflow[-1].result.failure_code == "media_filmstrip_queue_full"
        )
        release.set()
        deadline = time.monotonic() + 15
        while owner.active_work_count > 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert owner.active_work_count == 0
        _, deliveries = _await_samples(
            owner, (_request(second, scope=_scope("retry")),)
        )
        assert deliveries[Time.zero()].lifecycle is MediaSampleLifecycle.READY
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_samples_are_delivered_progressively(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module

    second_started = Event()
    release = Event()
    monkeypatch.setattr(
        filmstrip_module,
        "VideoSampleDecoder",
        _blocking_decoder_class(second_started, release, block_call=2),
    )
    owner = TimelineFilmstripOwner()
    first = _identity_for_fixture(
        "av_cfr_offset.mp4", 0, source_time=Time.zero()
    )
    second = _identity_for_fixture(
        "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
    )
    deliveries: list[object] = []
    try:
        owner.subscribe_batch(
            (_request(first), _request(second)), deliveries.append
        )
        assert second_started.wait(15)
        deadline = time.monotonic() + 5
        while not deliveries and time.monotonic() < deadline:
            time.sleep(0.01)
        # The first sample must be delivered while the second is still blocked.
        assert deliveries
        assert deliveries[0].lifecycle is MediaSampleLifecycle.READY
        assert deliveries[0].request.identity == first
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_single_batch_cannot_bypass_pending_work_capacity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module

    started = Event()
    release = Event()
    monkeypatch.setattr(
        filmstrip_module,
        "VideoSampleDecoder",
        _blocking_decoder_class(started, release),
    )
    owner = TimelineFilmstripOwner(max_workers=1, max_pending_works=1)
    try:
        busy = _identity_for_fixture("video_only.mp4", 0)
        first = _identity_for_fixture("av_cfr_offset.mp4", 0)
        second = _identity_for_fixture("video_rotated.mp4", 0)
        owner.subscribe(_request(busy, scope=_scope("busy")), lambda _d: None)
        assert started.wait(10)
        deliveries: list[object] = []
        owner.subscribe_batch(
            (_request(first, scope=_scope("first")), _request(second, scope=_scope("second"))),
            deliveries.append,
        )
        assert len(deliveries) == 2
        assert all(
            delivery.lifecycle is MediaSampleLifecycle.FAILED
            and delivery.result.failure_code == "media_filmstrip_queue_full"
            for delivery in deliveries
        )
        assert owner.active_work_count == 1
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_repeated_submit_and_cancel_does_not_grow_executor_queue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module

    started = Event()
    release = Event()
    monkeypatch.setattr(
        filmstrip_module,
        "VideoSampleDecoder",
        _blocking_decoder_class(started, release),
    )
    owner = TimelineFilmstripOwner(max_workers=1, max_pending_works=2)
    try:
        busy = _identity_for_fixture("video_only.mp4", 0)
        queued = _identity_for_fixture("av_cfr_offset.mp4", 0)
        owner.subscribe(_request(busy, scope=_scope("busy")), lambda _d: None)
        assert started.wait(10)
        for index in range(100):
            subscription = owner.subscribe(
                _request(queued, scope=_scope(f"cycle-{index}")),
                lambda _d: None,
            )
            assert owner.cancel(subscription)
        # The owner index and the real executor queue both stay bounded, and
        # no queued callable leaks out of the cancelled works.
        assert owner.active_work_count == 1
        assert owner.waiting_work_count == 0
        assert owner.running_work_count <= owner.worker_limit
        assert owner.executor_queue_depth <= owner.worker_limit
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_cache_verification_runs_off_the_caller_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module

    owner = TimelineFilmstripOwner()
    try:
        identity = _identity_for_fixture("video_only.mp4", 0)
        _, first = _await_samples(owner, (_request(identity),))
        assert first[Time.zero()].lifecycle is MediaSampleLifecycle.READY
        entered = Event()
        release = Event()
        real_stat = filmstrip_module._stat_regular_file

        def slow_stat(path):
            entered.set()
            release.wait(5)
            return real_stat(path)

        monkeypatch.setattr(filmstrip_module, "_stat_regular_file", slow_stat)
        deliveries: list[object] = []
        started_at = time.monotonic()
        owner.subscribe_batch(
            (_request(identity, scope=_scope("slow-verify")),),
            deliveries.append,
        )
        elapsed = time.monotonic() - started_at
        # The caller returns without performing the file check itself.
        assert elapsed < 1.0
        assert not deliveries
        assert entered.wait(5)
        assert not deliveries
        assert owner.executor_queue_depth <= owner.worker_limit
        release.set()
        deadline = time.monotonic() + 10
        while not deliveries and time.monotonic() < deadline:
            time.sleep(0.01)
        assert deliveries
        assert deliveries[-1].lifecycle is MediaSampleLifecycle.READY
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def _unresponsive_decoder_class(started, release, block_call=1):
    from movix.media._frame_sampling import VideoSampleDecoder

    state = {"calls": 0}

    class UnresponsiveDecoder(VideoSampleDecoder):
        def decode_at(self, source_time):
            state["calls"] += 1
            if state["calls"] == block_call:
                started.set()
                # Deliberately ignores cancellation: some physical decode work
                # cannot observe cancel_event until it returns.
                release.wait(30)
            return super().decode_at(source_time)

    return UnresponsiveDecoder


def test_cancelling_the_running_work_keeps_its_execution_slot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module

    started = Event()
    release = Event()
    monkeypatch.setattr(
        filmstrip_module,
        "VideoSampleDecoder",
        _unresponsive_decoder_class(started, release),
    )
    owner = TimelineFilmstripOwner(max_workers=1, max_pending_works=2)
    try:
        busy = _identity_for_fixture("video_only.mp4", 0)
        subscription = owner.subscribe(
            _request(busy, scope=_scope("busy")), lambda _d: None
        )
        assert started.wait(10)
        assert owner.cancel(subscription)
        # Acceptance is revoked immediately, but the physical worker is still
        # executing and must keep holding its slot.
        assert owner.active_work_count == 0
        assert owner.running_work_count == 1
        queued = _identity_for_fixture("av_cfr_offset.mp4", 0)
        for index in range(100):
            cycle = owner.subscribe(
                _request(queued, scope=_scope(f"cycle-{index}")),
                lambda _d: None,
            )
            assert owner.cancel(cycle)
        assert owner.waiting_work_count == 0
        assert owner.running_work_count <= owner.worker_limit
        assert owner.executor_queue_depth <= owner.worker_limit
    finally:
        release.set()
        deadline = time.monotonic() + 10
        while owner.running_work_count > 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        _close_filmstrip_owner(owner)


def test_cancel_during_completion_notification_keeps_queue_bounded() -> None:
    import threading

    owner = TimelineFilmstripOwner(max_workers=1, max_pending_works=1024)
    listener_entered = Event()
    listener_release = Event()

    def blocking_listener() -> None:
        # Pause only the worker's completion-notification phase; the
        # cancelling GUI thread must never block on a capacity notification.
        if threading.current_thread() is threading.main_thread():
            return
        listener_entered.set()
        listener_release.wait(30)

    token = owner.add_capacity_listener(blocking_listener)
    try:
        first = _identity_for_fixture("video_only.mp4", 0)
        _await_samples(owner, (_request(first),))
        # The work's completion notification is now blocking the only worker
        # thread, so the wrapper has not exited yet.
        assert listener_entered.wait(10)
        queued = _identity_for_fixture("av_cfr_offset.mp4", 0)
        for index in range(100):
            cycle = owner.subscribe(
                _request(queued, scope=_scope(f"cycle-{index}")),
                lambda _d: None,
            )
            assert owner.cancel(cycle)
        # A cancelled callable that is already queued in the executor keeps its
        # slot, so no further callables are submitted behind it.
        assert owner.waiting_work_count == 0
        assert owner.running_work_count == owner.worker_limit
        assert owner.executor_queue_depth == owner.worker_limit
    finally:
        listener_release.set()
        owner.remove_capacity_listener(token)
        deadline = time.monotonic() + 15
        while owner.executor_queue_depth > 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        _close_filmstrip_owner(owner)


def test_forward_samples_continue_the_open_decode_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Forward plan samples reuse the open decode run instead of re-seeking."""

    import movix.media._frame_sampling as sampling_module

    seek_offsets: list[object] = []
    real_open = sampling_module._open_input

    class _CountingContainer:
        def __init__(self, container) -> None:
            self._container = container

        def __getattr__(self, name):
            return getattr(self._container, name)

        def seek(self, offset, *args, **kwargs):
            seek_offsets.append(offset)
            return self._container.seek(offset, *args, **kwargs)

        def close(self) -> None:
            self._container.close()

    def counting_open(av, path):
        return _CountingContainer(real_open(av, path))

    monkeypatch.setattr(sampling_module, "_open_input", counting_open)
    identity_times = tuple(
        Time.seconds(Fraction(index, 10)) for index in range(8)
    )
    owner = TimelineFilmstripOwner()
    try:
        identities = [
            _identity_for_fixture(
                "av_sync_preview.mp4", 0, source_time=value
            )
            for value in identity_times
        ]
        _, deliveries = _await_samples(
            owner,
            tuple(_request(identity) for identity in identities),
        )
        assert all(
            deliveries[value].lifecycle is MediaSampleLifecycle.READY
            for value in identity_times
        )
        # The batch is planned in source order, so a dense forward plan needs
        # fewer seeks than samples instead of one seek per sample.
        assert len(seek_offsets) < len(identity_times)
    finally:
        _close_filmstrip_owner(owner)


def test_forward_decode_matches_independent_decoders() -> None:
    """Parallel forward decode matches default-thread independent seeks."""

    from movix.media._frame_sampling import VideoSampleDecoder

    identity = _identity_for_fixture("av_sync_preview.mp4", 0)
    source = identity.source
    times = tuple(Time.seconds(Fraction(index, 10)) for index in range(6))
    sequential = VideoSampleDecoder(source, Event())
    try:
        forward = [sequential.decode_at(value) for value in times]
    finally:
        sequential.close()
    for value, expected in zip(times, forward):
        independent = VideoSampleDecoder(source, Event())
        try:
            independent._stream.thread_type = "SLICE"
            independent._stream.codec_context.thread_count = 0
            actual = independent.decode_at(value)
        finally:
            independent.close()
        assert (
            actual.source_presentation_time
            == expected.source_presentation_time
        )
        assert actual.rgb_bytes == expected.rgb_bytes


def test_work_identities_are_decoded_in_source_order() -> None:
    owner = TimelineFilmstripOwner(max_workers=1)
    try:
        later = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time(3, 5)
        )
        earlier = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time.zero()
        )
        order: list[object] = []
        owner.subscribe_batch(
            (_request(later), _request(earlier)),
            lambda delivery: order.append(
                delivery.request.identity.source_presentation_time
            ),
        )
        deadline = time.monotonic() + 15
        while len(order) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert order == [Time.zero(), Time(3, 5)]
    finally:
        _close_filmstrip_owner(owner)


def test_warm_decoder_is_reused_by_a_later_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.media._frame_sampling import VideoSampleDecoder

    instances = 0

    class CountingDecoder(VideoSampleDecoder):
        def __init__(self, *args, **kwargs) -> None:
            nonlocal instances
            instances += 1
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(
        filmstrip_module, "VideoSampleDecoder", CountingDecoder
    )
    owner = TimelineFilmstripOwner()
    try:
        first = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time.zero()
        )
        _await_samples(owner, (_request(first),))
        assert instances == 1
        # A different sample of the same unchanged bound stream must not
        # re-open the container.
        second = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
        )
        _, deliveries = _await_samples(owner, (_request(second),))
        assert deliveries[Time(1, 5)].lifecycle is MediaSampleLifecycle.READY
        assert instances == 1
    finally:
        _close_filmstrip_owner(owner)


def test_interactive_sample_is_served_before_queued_visible_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P0 work jumps the queue; running work is never presented as preempted."""

    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.media._frame_sampling import VideoSampleDecoder

    decode_order: list[Time] = []
    armed = Event()
    started = Event()
    release = Event()
    real_decode = VideoSampleDecoder.decode_at

    class GatedDecoder(VideoSampleDecoder):
        def decode_at(self, source_time, *args, **kwargs):
            if armed.is_set() and not started.is_set():
                started.set()
                assert release.wait(10.0)
            decode_order.append(source_time)
            return real_decode(self, source_time, *args, **kwargs)

    monkeypatch.setattr(filmstrip_module, "VideoSampleDecoder", GatedDecoder)
    owner = TimelineFilmstripOwner(max_workers=1)
    try:
        running = _identity_for_path(
            (MEDIA_ROOT / "av_cfr_offset.mp4").resolve(),
            0,
            source_time=Time.zero(),
        )
        _, running_deliveries = _await_samples(owner, (_request(running),))
        assert (
            running_deliveries[Time.zero()].lifecycle
            is MediaSampleLifecycle.READY
        )

        other_source = _identity_for_path(
            (MEDIA_ROOT / "av_sync_preview.mp4").resolve(),
            0,
            source_time=Time.zero(),
        )
        interactive = _identity_for_path(
            (MEDIA_ROOT / "av_cfr_offset.mp4").resolve(),
            0,
            source_time=Time(1, 5),
        )
        blocked = _identity_for_path(
            (MEDIA_ROOT / "av_cfr_offset.mp4").resolve(),
            0,
            source_time=Time(2, 5),
        )
        armed.set()
        completed: list[Time] = []
        owner.subscribe(
            _request(blocked),
            lambda delivery: completed.append(Time(1, 2)),
        )
        assert started.wait(10.0)
        # Queue one older visible work and then an interactive sample.
        owner.subscribe(
            _request(other_source),
            lambda delivery: completed.append(Time(1, 3)),
        )
        owner.subscribe(
            _request(
                interactive,
                priority=TimelineFilmstripSamplePriority.INTERACTIVE,
            ),
            lambda delivery: completed.append(Time(1, 4)),
        )
        deadline = Event()
        while owner.waiting_work_count < 2:
            assert not deadline.wait(5.0), "priority works were not queued"
        release.set()
        while len(completed) < 3:
            assert not deadline.wait(10.0), "priority deliveries timed out"
        # The already-running visible work finishes first, then the queued
        # interactive sample, then the older visible work.
        assert decode_order[1:] == [Time(2, 5), Time(1, 5), Time.zero()]
        # Warm decoder reuse: only the two distinct source files open.
        assert owner.decoder_open_count == 2
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_revoked_cells_stop_decoding_after_an_overlapping_subscription_remains(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancelling most of a work must not keep decoding the revoked cells.

    A neighbour cell that is still subscribed keeps the work (and its single
    decoder run) alive; the cells whose subscription was revoked must not be
    decoded at all.
    """

    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.media._frame_sampling import VideoSampleDecoder

    decoded: list[Fraction] = []
    started = Event()
    release = Event()
    real_decode = VideoSampleDecoder.decode_at

    class GatedDecoder(VideoSampleDecoder):
        def decode_at(self, source_time, *args, **kwargs):
            decoded.append(source_time.to_fraction())
            if len(decoded) == 1:
                started.set()
                assert release.wait(10.0)
            return real_decode(self, source_time, *args, **kwargs)

    monkeypatch.setattr(filmstrip_module, "VideoSampleDecoder", GatedDecoder)
    path = (MEDIA_ROOT / "av_cfr_offset.mp4").resolve()
    times = (Time.zero(), Time(1, 10), Time(2, 10), Time(3, 10))
    requests = tuple(
        _request(_identity_for_path(path, 0, source_time=value))
        for value in times
    )
    owner = TimelineFilmstripOwner(max_workers=1)
    deliveries: list[object] = []
    try:
        subscriptions = owner.subscribe_batch(requests, deliveries.append)
        assert started.wait(10.0)
        for subscription in subscriptions[1:]:
            assert owner.cancel(subscription)
        release.set()
        deadline = time.monotonic() + 15.0
        while owner.active_work_count and time.monotonic() < deadline:
            time.sleep(0.02)
        assert owner.active_work_count == 0
        # Only the still-subscribed cell reached the decoder.
        assert decoded == [Fraction(0)]
        assert [
            item.lifecycle
            for item in deliveries
            if item.lifecycle is MediaSampleLifecycle.READY
        ]
        assert owner.cancelled_subscription_count == 3
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_running_refinement_yields_to_a_new_viewports_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A new viewport's temporary images never wait for a whole old refinement.

    The refinement work is mid-group (it has already refined one cell) when the
    new viewport subscribes; the running work must hand its worker over after
    the decode in flight instead of refining the rest of the old group first.
    """

    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.media._frame_sampling import VideoSampleDecoder

    order: list[tuple[str, Fraction]] = []
    entered_refine = Event()
    release_refine = Event()
    real_preview = VideoSampleDecoder.decode_keyframe_preview
    real_decode = VideoSampleDecoder.decode_at

    class GatedDecoder(VideoSampleDecoder):
        def decode_keyframe_preview(self, source_time, *args, **kwargs):
            order.append(("preview", source_time.to_fraction()))
            return real_preview(self, source_time)

        def decode_at(self, source_time, *args, **kwargs):
            order.append(("exact", source_time.to_fraction()))
            if len(order) == 5:
                entered_refine.set()
                assert release_refine.wait(10.0)
            return real_decode(self, source_time, *args, **kwargs)

    monkeypatch.setattr(filmstrip_module, "VideoSampleDecoder", GatedDecoder)
    wide_path = (MEDIA_ROOT / "av_cfr_offset.mp4").resolve()
    wide = tuple(
        _request(
            _identity_for_path(wide_path, 0, source_time=Time(index, 10)),
            progressive=True,
            scope=_scope("wide"),
        )
        for index in range(4)
    )
    other = _request(
        _identity_for_path(
            (MEDIA_ROOT / "av_sync_preview.mp4").resolve(),
            0,
            source_time=Time.zero(),
        ),
        progressive=True,
        scope=_scope("other"),
    )
    owner = TimelineFilmstripOwner(max_workers=1)
    deliveries: list[object] = []
    try:
        owner.subscribe_batch(wide, deliveries.append)
        assert entered_refine.wait(10.0), "refinement never started"
        other_deliveries: list[object] = []
        other_done = Event()

        def accept_other(delivery):
            other_deliveries.append(delivery)
            if delivery.result.artifact is not None:
                other_done.set()

        owner.subscribe(other, accept_other)
        release_refine.set()
        assert other_done.wait(20.0), "new viewport preview was blocked"
        # Temporary images of the new viewport land right after the decode the
        # old work already had in flight, not after the old group's refinement.
        assert [name for name, _ in order[:6]] == [
            "preview",
            "preview",
            "preview",
            "preview",
            "exact",
            "preview",
        ]
        assert order[5][1] == Time.zero().to_fraction()
    finally:
        release_refine.set()
        _close_filmstrip_owner(owner)


def test_prefetch_work_never_precedes_the_visible_viewport() -> None:
    owner = TimelineFilmstripOwner(max_workers=1)
    try:
        visible = _request(
            _identity_for_path(
                (MEDIA_ROOT / "av_sync_preview.mp4").resolve(),
                0,
                source_time=Time.zero(),
            )
        )
        prefetch = _request(
            _identity_for_path(
                (MEDIA_ROOT / "av_cfr_offset.mp4").resolve(),
                0,
                source_time=Time(2, 5),
            ),
            priority=TimelineFilmstripSamplePriority.PREFETCH,
        )
        subscriptions, deliveries = _await_samples(
            owner, (visible, prefetch)
        )
        assert len(subscriptions) == 2
        assert deliveries[Time.zero()].lifecycle is MediaSampleLifecycle.READY
        assert deliveries[Time(2, 5)].lifecycle is MediaSampleLifecycle.READY
        assert owner.prefetch_identity_count() == 0
    finally:
        _close_filmstrip_owner(owner)


def _progressive_request(
    identity: TimelineFilmstripSampleIdentity,
    *,
    tolerance: Time,
    progressive: bool = True,
) -> TimelineFilmstripSampleRequest:
    return TimelineFilmstripSampleRequest(
        scope=_scope(),
        generation=1,
        identity=identity,
        priority=TimelineFilmstripSamplePriority.VISIBLE,
        progressive=progressive,
        nearby_source_tolerance=tolerance,
    )


def test_neighbour_cached_image_fills_a_new_cell_then_exact_replaces_it() -> None:
    """A missing cell borrows a nearby accurate sample, never as evidence."""

    from movix.media import TimelineFilmstripSampleQuality

    owner = TimelineFilmstripOwner(max_workers=1)
    try:
        first = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
        )
        # One grid step (1 s) away: the adjacent planned cell.
        second = replace(
            first, source_presentation_time=Time(2, 5)
        )
        _await_samples(
            owner,
            (_request(first),),
        )
        assert owner.cache_size == 1
        opened = owner.decoder_open_count
        previews: list[object] = []
        exact: list[object] = []
        done = Event()

        def accept(delivery):
            if delivery.lifecycle is MediaSampleLifecycle.PENDING:
                previews.append(delivery)
            elif delivery.lifecycle is MediaSampleLifecycle.READY:
                exact.append(delivery)
                done.set()

        owner.subscribe_batch(
            (_progressive_request(second, tolerance=Time.seconds(1)),),
            accept,
        )
        deadline = time.monotonic() + 10.0
        while not previews and time.monotonic() < deadline:
            time.sleep(0.01)
        assert previews, "the neighbouring cached image was never delivered"
        artifact = previews[0].result.artifact
        assert artifact is not None
        assert artifact.quality is (
            TimelineFilmstripSampleQuality.NEIGHBOUR_PREVIEW
        )
        assert artifact.identity == second
        assert artifact.origin_identity == first
        # The temporary image reports the exact source frame it shows, never
        # the requested (exact) sample time.
        assert artifact.source_presentation_time <= Time(1, 5)
        assert done.wait(15.0)
        final = exact[-1].result.artifact
        assert final is not None
        assert final.quality is TimelineFilmstripSampleQuality.ACCURATE
        assert final.identity == second
        assert final.origin_identity is None
        assert owner.decoder_open_count >= opened
        assert owner.active_subscription_count == 0
    finally:
        _close_filmstrip_owner(owner)


def test_neighbour_reuse_is_bounded_by_its_tolerance() -> None:
    """A far cached image is never stretched over a distant cell."""

    from movix.media import TimelineFilmstripSampleQuality

    owner = TimelineFilmstripOwner(max_workers=1)
    try:
        first = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
        )
        distant = replace(first, source_presentation_time=Time(2, 5))
        _await_samples(owner, (_request(first),))
        qualities: list[object] = []
        done = Event()

        def accept(delivery):
            artifact = delivery.result.artifact
            if artifact is not None:
                qualities.append(artifact.quality)
            if delivery.lifecycle is MediaSampleLifecycle.READY:
                done.set()

        owner.subscribe_batch(
            (
                _progressive_request(
                    distant, tolerance=Time.seconds(Fraction(1, 100))
                ),
            ),
            accept,
        )
        assert done.wait(15.0)
        # 0.2 s apart is outside the 0.01 s tolerance: no borrowed image at all,
        # while a genuinely decoded sync picture is still allowed.
        assert qualities
        assert all(
            quality is not TimelineFilmstripSampleQuality.NEIGHBOUR_PREVIEW
            for quality in qualities
        )
        assert qualities[-1] is TimelineFilmstripSampleQuality.ACCURATE
    finally:
        _close_filmstrip_owner(owner)


def test_neighbour_reuse_never_crosses_a_source_group() -> None:
    """Another Asset, revision or raster size never supplies temporary pixels."""

    from movix.media import TimelineFilmstripSampleQuality

    owner = TimelineFilmstripOwner(max_workers=1)
    try:
        first = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
        )
        _await_samples(owner, (_request(first),))
        different_size = replace(
            first,
            source_presentation_time=Time(2, 5),
            display_width_pixels=first.display_width_pixels + 8,
        )
        different_revision = replace(
            first,
            source_presentation_time=Time(2, 5),
            media_revision=first.media_revision + 1,
        )
        for identity in (different_size, different_revision):
            deliveries: list[object] = []
            subscription = owner.subscribe_batch(
                (_progressive_request(identity, tolerance=Time.seconds(2)),),
                deliveries.append,
            )[0]
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                current = owner.observe(subscription)
                if current is None or current.lifecycle is not (
                    MediaSampleLifecycle.PENDING
                ):
                    break
                time.sleep(0.01)
            assert not any(
                delivery.result.artifact is not None
                and delivery.result.artifact.quality
                is TimelineFilmstripSampleQuality.NEIGHBOUR_PREVIEW
                for delivery in deliveries
            ), "a temporary image crossed its source group"
    finally:
        _close_filmstrip_owner(owner)


def test_disk_cache_restores_samples_without_decoding(tmp_path) -> None:
    """A reopened owner serves accurate pixels from disk, never a decode."""

    import movix.media.timeline_filmstrip as implementation

    identity = _identity_for_fixture(
        "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
    )
    cache_dir = tmp_path / "filmstrip-cache"
    first_owner = TimelineFilmstripOwner(
        disk_cache_directory=cache_dir,
        max_disk_cache_bytes=8 * 1024 * 1024,
    )
    try:
        _, deliveries = _await_samples(first_owner, (_request(identity),))
        artifact = deliveries[Time(1, 5)].result.artifact
        assert artifact is not None
        assert first_owner.disk_cache_write_count == 1
        entries, total_bytes = first_owner.disk_cache_usage()
        assert entries == 1 and total_bytes > 0
    finally:
        _close_filmstrip_owner(first_owner)

    class CountingDecoder(implementation.VideoSampleDecoder):
        instances = 0

        def __init__(self, *args, **kwargs) -> None:
            type(self).instances += 1
            super().__init__(*args, **kwargs)

    monkeypatch_target = implementation.VideoSampleDecoder
    implementation.VideoSampleDecoder = CountingDecoder
    second_owner = TimelineFilmstripOwner(
        disk_cache_directory=cache_dir,
        max_disk_cache_bytes=8 * 1024 * 1024,
    )
    try:
        _, deliveries = _await_samples(second_owner, (_request(identity),))
        restored = deliveries[Time(1, 5)].result.artifact
        assert restored is not None
        assert restored.rgb_bytes == artifact.rgb_bytes
        assert restored.source_presentation_time == (
            artifact.source_presentation_time
        )
        assert second_owner.disk_cache_hit_count == 1
        assert CountingDecoder.instances == 0
        assert second_owner.decoder_open_count == 0
    finally:
        _close_filmstrip_owner(second_owner)
        implementation.VideoSampleDecoder = monkeypatch_target




def test_disk_cache_ignores_corrupt_entries_and_rederives(tmp_path) -> None:
    identity = _identity_for_fixture(
        "av_cfr_offset.mp4", 0, source_time=Time(1, 5)
    )
    cache_dir = tmp_path / "filmstrip-cache"
    owner = TimelineFilmstripOwner(disk_cache_directory=cache_dir)
    try:
        _, deliveries = _await_samples(owner, (_request(identity),))
        expected = deliveries[Time(1, 5)].result.artifact
        assert expected is not None
        files = sorted(cache_dir.glob("*.fs"))
        assert len(files) == 1
        payload = bytearray(files[0].read_bytes())
        payload[-1] ^= 0xFF
        files[0].write_bytes(bytes(payload))
    finally:
        _close_filmstrip_owner(owner)

    reopened = TimelineFilmstripOwner(disk_cache_directory=cache_dir)
    try:
        _, deliveries = _await_samples(reopened, (_request(identity),))
        artifact = deliveries[Time(1, 5)].result.artifact
        assert artifact is not None
        assert artifact.rgb_bytes == expected.rgb_bytes
        # The corrupt file was a miss, not a failure, and it was replaced.
        assert reopened.disk_cache_hit_count == 0
        assert reopened.disk_cache_write_count == 1
        entries, total = reopened.disk_cache_usage()
        assert entries == 1 and total > 0
    finally:
        _close_filmstrip_owner(reopened)


def test_disk_cache_evicts_to_its_byte_budget(tmp_path) -> None:
    cache_dir = tmp_path / "filmstrip-cache"
    identity = _identity_for_fixture(
        "av_cfr_offset.mp4", 0, source_time=Time.zero()
    )
    owner = TimelineFilmstripOwner(
        disk_cache_directory=cache_dir,
        max_disk_cache_bytes=1,
    )
    try:
        _await_samples(owner, (_request(identity),))
        assert owner.disk_cache_write_count == 1
        entries, total = owner.disk_cache_usage()
        assert entries == 0
        assert total == 0
    finally:
        _close_filmstrip_owner(owner)


def test_disk_cache_is_a_pure_derived_resource(tmp_path) -> None:
    """The cache never enters the Project: deleting it costs one re-decode."""

    import shutil

    cache_dir = tmp_path / "filmstrip-cache"
    identity = _identity_for_fixture(
        "av_cfr_offset.mp4", 0, source_time=Time(3, 5)
    )
    owner = TimelineFilmstripOwner(disk_cache_directory=cache_dir)
    try:
        _await_samples(owner, (_request(identity),))
    finally:
        _close_filmstrip_owner(owner)
    shutil.rmtree(cache_dir)

    reopened = TimelineFilmstripOwner(disk_cache_directory=cache_dir)
    try:
        _, deliveries = _await_samples(reopened, (_request(identity),))
        assert deliveries[Time(3, 5)].lifecycle is MediaSampleLifecycle.READY
        assert reopened.disk_cache_hit_count == 0
        assert reopened.decoder_open_count == 1
    finally:
        _close_filmstrip_owner(reopened)


def test_close_scope_releases_the_warm_decoders_of_that_tab() -> None:
    """A closed tab must not leave its codec working set in the warm pool.

    One warm 4K decoder keeps the codec thread-frame pool plus its pending and
    previous frames alive; the count-bounded warm pool is only useful to the
    observation scope that sampled it, so closing that scope releases it.
    """

    owner = TimelineFilmstripOwner()
    scope = _scope("closing-tab")
    try:
        identity = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time.zero()
        )
        _, deliveries = _await_samples(
            owner, (_request(identity, scope=scope),)
        )
        assert deliveries[Time.zero()].lifecycle is MediaSampleLifecycle.READY
        assert len(owner._idle_decoders) == 1

        assert owner.close_scope(scope) == 0
        assert len(owner._idle_decoders) == 0
        assert not owner._idle_decoder_scopes
    finally:
        _close_filmstrip_owner(owner)


def test_close_scope_keeps_the_warm_decoders_of_other_scopes() -> None:
    """Only the decoders whose recorded scope closed are released."""

    owner = TimelineFilmstripOwner()
    sampled = _scope("sampled-tab")
    other = _scope("other-tab")
    try:
        identity = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time.zero()
        )
        _, deliveries = _await_samples(
            owner, (_request(identity, scope=sampled),)
        )
        assert deliveries[Time.zero()].lifecycle is MediaSampleLifecycle.READY
        assert len(owner._idle_decoders) == 1

        assert owner.close_scope(other) == 0
        assert len(owner._idle_decoders) == 1

        assert owner.close_scope(sampled) == 0
        assert not owner._idle_decoders
        assert not owner._idle_decoder_scopes
    finally:
        _close_filmstrip_owner(owner)


def test_cancelled_work_does_not_refill_the_warm_decoder_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A work cancelled by its closed scope must not re-warm a decoder.

    Otherwise a tab that closes while a sample is in flight would leave a warm
    decoder behind with no scope left to release it.
    """

    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.media._frame_sampling import VideoSampleDecoder

    started = Event()
    release = Event()

    class BlockingDecoder(VideoSampleDecoder):
        def decode_at(self, source_time):
            started.set()
            while not self.cancel_event.is_set() and not release.is_set():
                release.wait(0.01)
            return super().decode_at(source_time)

    monkeypatch.setattr(filmstrip_module, "VideoSampleDecoder", BlockingDecoder)
    owner = TimelineFilmstripOwner()
    scope = _scope("in-flight-tab")
    try:
        identity = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time.zero()
        )
        owner.subscribe_batch(
            (_request(identity, scope=scope),), lambda _delivery: None
        )
        assert started.wait(10)
        assert owner.close_scope(scope) == 1
        release.set()
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if not owner.active_work_count:
                break
            time.sleep(0.02)
        assert not owner._idle_decoders
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def test_close_tab_releases_the_warm_decoders_recorded_for_that_tab() -> None:
    """The Workspace knows the tab identity, not the last observation scope."""

    owner = TimelineFilmstripOwner()
    tab_scope = _scope("closing-tab")
    try:
        identity = _identity_for_fixture(
            "av_cfr_offset.mp4", 0, source_time=Time.zero()
        )
        _, deliveries = _await_samples(
            owner, (_request(identity, scope=tab_scope),)
        )
        assert deliveries[Time.zero()].lifecycle is MediaSampleLifecycle.READY
        assert len(owner._idle_decoders) == 1

        owner.close_tab("another-tab")
        assert len(owner._idle_decoders) == 1

        owner.close_tab(tab_scope.tab_id)
        assert not owner._idle_decoders
        assert not owner._idle_decoder_scopes
    finally:
        _close_filmstrip_owner(owner)


def test_visible_filmstrip_cell_still_delivers_while_background_decode_is_paused() -> None:
    """A Preview interaction parks background work, never the visible Timeline.

    The user is looking at these cells, so they keep decoding while the
    physical FULL_SCAN, Timeline prefetch and card thumbnails are parked.
    """

    from movix.media import (
        background_decode_pause,
        background_decode_pause_depth,
    )

    identity = _identity_for_path(_FIXTURE_25FPS, 0, source_time=Time.zero())
    owner = TimelineFilmstripOwner(max_workers=1)
    pause = background_decode_pause("preview_scrub")
    try:
        assert background_decode_pause_depth() == 1
        _subscriptions, deliveries = _await_samples(
            owner,
            (_request(identity),),
            timeout=30.0,
        )
        delivery = next(iter(deliveries.values()))
        assert delivery.lifecycle is MediaSampleLifecycle.READY
    finally:
        pause.release()
        _close_filmstrip_owner(owner)
    assert background_decode_pause_depth() == 0


def test_prefetch_yields_while_background_decode_is_paused() -> None:
    """Prefetch is background work: it starts only after the pause is released."""

    from movix.media import background_decode_pause

    identity = _identity_for_path(_FIXTURE_25FPS, 0, source_time=Time.zero())
    owner = TimelineFilmstripOwner(max_workers=1)
    pause = background_decode_pause("preview_playback")
    deliveries: list[object] = []
    try:
        owner.subscribe_batch(
            (
                _request(
                    identity,
                    priority=TimelineFilmstripSamplePriority.PREFETCH,
                ),
            ),
            deliveries.append,
        )
        deadline = time.monotonic() + 0.5
        while time.monotonic() < deadline:
            assert deliveries == []
            time.sleep(0.02)
    finally:
        pause.release()
    deadline = time.monotonic() + 30.0
    while not deliveries and time.monotonic() < deadline:
        time.sleep(0.01)
    try:
        assert deliveries, "prefetch never resumed after the pause was released"
        assert deliveries[0].lifecycle is MediaSampleLifecycle.READY
    finally:
        _close_filmstrip_owner(owner)


def test_visible_filmstrip_cell_delivers_while_a_preview_lease_is_stuck() -> None:
    """A stuck interactive Preview demand cannot stall the visible Timeline."""

    from movix.media import interactive_decode_priority

    identity = _identity_for_path(_FIXTURE_25FPS, 0, source_time=Time.zero())
    owner = TimelineFilmstripOwner(max_workers=1)
    with interactive_decode_priority("stuck_preview_demand"):
        _subscriptions, deliveries = _await_samples(
            owner,
            (_request(identity),),
            timeout=30.0,
        )
        delivery = next(iter(deliveries.values()))
        assert delivery.lifecycle is MediaSampleLifecycle.READY
    _close_filmstrip_owner(owner)


def test_loaded_region_returns_from_cache_without_opening_a_decoder() -> None:
    """Returning to an already loaded region costs no new decoder."""

    identity = _identity_for_path(_FIXTURE_25FPS, 0, source_time=Time.zero())
    owner = TimelineFilmstripOwner(max_workers=1)
    try:
        _subscriptions, deliveries = _await_samples(
            owner,
            (_request(identity),),
            timeout=30.0,
        )
        assert next(iter(deliveries.values())).lifecycle is (
            MediaSampleLifecycle.READY
        )
        opens = owner.decoder_open_count
        _subscriptions_again, deliveries_again = _await_samples(
            owner,
            (_request(identity, scope=_scope("tab-2")),),
            timeout=30.0,
        )
        assert next(iter(deliveries_again.values())).lifecycle is (
            MediaSampleLifecycle.READY
        )
        assert owner.decoder_open_count == opens
    finally:
        _close_filmstrip_owner(owner)
