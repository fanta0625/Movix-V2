"""Timeline filmstrip decoding from the original media and verified proxies.

The media owner never decides whether a proxy is trustworthy: the
``TimelineFilmstripDecodeSourcePort`` (implemented by
``movix.app.RuntimeDecodeSourceResolver``'s adapter) hands it a binding that is
already proven equivalent, and these tests pin what the owner owes the
consumer afterwards:

* ORIGINAL and PROXY pixels can never share a memory or disk cache entry;
* an accurate proxy sample carries its full provenance;
* temporary images (keyframe/neighbour) stay temporary and never cross a decode
  source;
* a proxy that cannot be decoded falls back to the original media with a typed
  reason instead of leaving the strip blank;
* a replaced proxy payload is a cache miss, and the follow-up decode falls back
  to original pixels instead of publishing stale ones.

Proxy *equivalence* itself is owned by ``tests/app/test_runtime_decode_source.py``
and ``tests/media/test_proxy_media.py``; here the port is a stand-in that owns
exactly what the resolver owns in production.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import importlib.util
import os
from pathlib import Path
import time
from threading import Event

import pytest

from movix.core import (
    FrameRate,
    StreamKind,
    Time,
    VideoDisplayTransform,
)
from movix.media import (
    FILMSTRIP_DECODE_SOURCE_ORIGINAL,
    PROXY_GENERATOR_VERSION,
    ProxySpec,
    FILMSTRIP_DECODE_SOURCE_PROXY,
    FILMSTRIP_PROXY_DECODE_FAILED_REASON,
    CadenceProbeMode,
    MediaLocationObservation,
    MediaObservationScope,
    MediaSampleLifecycle,
    MediaUriKind,
    SampleDecodeFile,
    TimelineFilmstripDecodeBinding,
    TimelineFilmstripDecodeSourceKind,
    TimelineFilmstripOwner,
    TimelineFilmstripSampleIdentity,
    TimelineFilmstripSamplePriority,
    TimelineFilmstripSampleQuality,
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
_ORIGINAL_FIXTURE = (MEDIA_ROOT / "preview_25fps.mp4").resolve()
_PROXY_FIXTURE = (MEDIA_ROOT / "video_vfr.mp4").resolve()


def _scope(name: str = "tab-proxy") -> MediaObservationScope:
    return MediaObservationScope(
        tab_id=name,
        session_id=f"session-{name}",
        runtime_id=f"runtime-{name}",
        runtime_generation=1,
        project_id="project-proxy-1",
        project_revision=0,
        source_context_id=f"source-{name}",
        source_context_revision=0,
    )


def _proxy_decode_file(
    path: Path,
    display_transform: VideoDisplayTransform,
) -> SampleDecodeFile:
    """The verified derived-file descriptor of one real file.

    In production the resolver produces this from published proxy metadata; the
    media owner only needs the probed facts and the stat identity it must keep
    re-proving before and after every decode.
    """

    probe = probe_local_media(path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    stream = next(
        value for value in probe.streams if value.kind is StreamKind.VIDEO
    )
    stat_result = path.stat()
    rate = stream.frame_rate
    return SampleDecodeFile(
        path=path,
        kind=FILMSTRIP_DECODE_SOURCE_PROXY,
        byte_size=stat_result.st_size,
        modified_time_ns=stat_result.st_mtime_ns,
        coded_width_pixels=int(stream.coded_width_pixels),
        coded_height_pixels=int(stream.coded_height_pixels),
        pixel_aspect_ratio=Fraction(
            1 if stream.pixel_aspect_ratio is None else stream.pixel_aspect_ratio
        ),
        first_presentation_time=stream.first_presentation_time,
        duration=stream.duration,
        frame_rate=(
            None
            if rate is None
            else FrameRate(int(rate.numerator), int(rate.denominator))
        ),
        display_transform=display_transform,
    )


def _identity(
    *,
    source_time: Time = Time(1, 5),
    width_pixels: int = 24,
    height_pixels: int = 16,
) -> TimelineFilmstripSampleIdentity:
    target = local_media_target(str(_ORIGINAL_FIXTURE))
    probe = probe_local_media(
        _ORIGINAL_FIXTURE,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    project = make_empty_project(name="Proxy filmstrip", project_id="project-p1")
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-filmstrip-proxy",
        name="Proxy filmstrip asset",
        semantic_media_target=target,
        confirmed_stream_ids=("video-stream-0",),
    )
    stream = next(
        value
        for value in asset.streams
        if value.binding is not None
        and value.binding.container_stream_index == 0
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


def _proxy_binding(
    identity: TimelineFilmstripSampleIdentity,
    *,
    proxy_path: Path | None = None,
    revision: str = "proxy-revision-1",
) -> TimelineFilmstripDecodeBinding:
    path = _PROXY_FIXTURE if proxy_path is None else proxy_path
    decode_file = _proxy_decode_file(path, identity.display_transform)
    return TimelineFilmstripDecodeBinding(
        kind=TimelineFilmstripDecodeSourceKind.PROXY,
        source_identity=f"proxy:test-binding:{revision}",
        original_media_revision="revision-digest-1",
        stream_binding=identity.binding,
        raster_scale=Fraction(
            decode_file.coded_height_pixels,
            max(decode_file.coded_height_pixels, 1),
        ),
        derived_width_pixels=identity.display_width_pixels,
        derived_height_pixels=identity.display_height_pixels,
        decode_file=decode_file,
        proxy_revision=revision,
        proxy_spec=ProxySpec(),
        generator_version=PROXY_GENERATOR_VERSION,
    )


def _request(
    identity: TimelineFilmstripSampleIdentity,
    *,
    progressive: bool = False,
    tolerance: Time | None = None,
    priority: TimelineFilmstripSamplePriority = (
        TimelineFilmstripSamplePriority.VISIBLE
    ),
) -> TimelineFilmstripSampleRequest:
    return TimelineFilmstripSampleRequest(
        scope=_scope(),
        generation=1,
        identity=identity,
        priority=priority,
        progressive=progressive,
        nearby_source_tolerance=tolerance,
    )


class _Port:
    """Stand-in for the resolver adapter: returns one exact binding."""

    def __init__(self, binding_factory) -> None:
        self._binding_factory = binding_factory
        self.calls: list[tuple[Time, Time]] = []

    def resolve_filmstrip_decode_source(
        self,
        identity: TimelineFilmstripSampleIdentity,
        *,
        original_path: Path,
        latest_source_time: Time,
        proxy_mode: object = None,
    ) -> TimelineFilmstripDecodeBinding | None:
        self.calls.append((identity.source_presentation_time, latest_source_time))
        return self._binding_factory(identity, original_path)


def _close(owner: TimelineFilmstripOwner) -> None:
    owner.close()
    owner._executor.shutdown(wait=True)


def _await_samples(owner, requests, *, timeout: float = 20.0):
    deliveries: dict[tuple[Time, str], object] = {}
    done = Event()
    subscriptions = owner.subscribe_batch(
        tuple(requests),
        lambda delivery: (
            deliveries.__setitem__(
                (
                    delivery.request.identity.source_presentation_time,
                    delivery.lifecycle.value,
                ),
                delivery,
            ),
            done.set()
            if sum(
                delivery.lifecycle
                in {MediaSampleLifecycle.READY, MediaSampleLifecycle.FAILED}
                for delivery in deliveries.values()
            )
            >= len(requests)
            else None,
        ),
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if sum(
            delivery.lifecycle
            in {MediaSampleLifecycle.READY, MediaSampleLifecycle.FAILED}
            for delivery in deliveries.values()
        ) >= len(requests):
            break
        done.wait(0.02)
    finals = {
        key[0]: delivery
        for key, delivery in deliveries.items()
        if delivery.lifecycle
        in {MediaSampleLifecycle.READY, MediaSampleLifecycle.FAILED}
    }
    assert len(finals) == len(requests), "filmstrip samples did not complete"
    return subscriptions, deliveries, finals


def test_original_and_proxy_pixels_never_share_a_cache_entry() -> None:
    identity = _identity()
    proxy = _proxy_binding(identity)
    active = {"binding": proxy}
    port = _Port(lambda item, _path: active["binding"])
    owner = TimelineFilmstripOwner(decode_source_port=port)
    try:
        _, _, proxy_deliveries = _await_samples(
            owner, (_request(identity),)
        )
        proxy_artifact = proxy_deliveries[
            identity.source_presentation_time
        ].result.artifact
        assert proxy_artifact is not None
        assert proxy_artifact.decode_source_kind == FILMSTRIP_DECODE_SOURCE_PROXY
        assert owner.cache_size == 1

        # The very same sample identity, now decoded from the original media,
        # must not be served by the proxy entry.
        active["binding"] = None
        _, _, original_deliveries = _await_samples(
            owner, (_request(identity),)
        )
        original_artifact = original_deliveries[
            identity.source_presentation_time
        ].result.artifact
        assert original_artifact is not None
        assert (
            original_artifact.decode_source_kind
            == FILMSTRIP_DECODE_SOURCE_ORIGINAL
        )
        assert original_artifact.identity == proxy_artifact.identity
        assert owner.cache_size == 2
        assert owner.memory_cache_hit_count == 0
        # Different physical files, so the pixels themselves must differ.
        assert original_artifact.rgb_bytes != proxy_artifact.rgb_bytes
        assert owner.decode_source_statistics()["proxy_accurate_samples"] == 1
        assert owner.decode_source_statistics()["original_accurate_samples"] == 1
    finally:
        _close(owner)


def test_accurate_proxy_sample_carries_full_provenance() -> None:
    identity = _identity()
    proxy = _proxy_binding(identity, revision="proxy-revision-7")
    owner = TimelineFilmstripOwner(
        decode_source_port=_Port(lambda item, _path: proxy)
    )
    try:
        _, _, deliveries = _await_samples(owner, (_request(identity),))
        artifact = deliveries[identity.source_presentation_time].result.artifact
        assert artifact is not None and not artifact.is_preview
        source = artifact.decode_source
        assert source is not None
        assert artifact.decode_source_kind == FILMSTRIP_DECODE_SOURCE_PROXY
        assert artifact.decode_source_identity == "proxy:test-binding:proxy-revision-7"
        assert artifact.proxy_revision == "proxy-revision-7"
        assert source.proxy_spec == ProxySpec()
        assert source.proxy_spec.generator_version == PROXY_GENERATOR_VERSION
        assert source.generator_version == PROXY_GENERATOR_VERSION
        assert source.stream_binding == identity.binding
        assert source.original_media_revision == "revision-digest-1"
        assert source.derived_width_pixels == identity.display_width_pixels
        assert source.derived_height_pixels == identity.display_height_pixels
        assert artifact.source_presentation_time >= Time.zero()
        assert artifact.cache_key is not None
        assert artifact.cache_key.decode_source == source
    finally:
        _close(owner)


def test_proxy_keyframe_preview_stays_a_temporary_image(monkeypatch) -> None:
    import movix.media.timeline_filmstrip as implementation

    identity = _identity()
    proxy = _proxy_binding(identity)
    release = Event()
    preview_seen = Event()
    original = implementation.VideoSampleDecoder

    class GatedDecoder(original):
        def decode_at(self, source_time):
            preview_seen.set()
            assert release.wait(10)
            return super().decode_at(source_time)

    monkeypatch.setattr(implementation, "VideoSampleDecoder", GatedDecoder)
    owner = TimelineFilmstripOwner(
        decode_source_port=_Port(lambda item, _path: proxy)
    )
    previews: list[object] = []
    subscription = None
    try:
        subscription = owner.subscribe(
            _request(identity, progressive=True), previews.append
        )
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            current = owner.observe(subscription)
            if (
                current is not None
                and current.result.artifact is not None
                and current.result.artifact.is_preview
            ):
                break
            time.sleep(0.01)
        pending = owner.observe(subscription)
        assert pending is not None
        artifact = pending.result.artifact
        assert artifact is not None
        assert artifact.quality is TimelineFilmstripSampleQuality.KEYFRAME_PREVIEW
        assert artifact.decode_source_kind == FILMSTRIP_DECODE_SOURCE_PROXY
        assert pending.lifecycle is MediaSampleLifecycle.PENDING
        assert preview_seen.wait(10)
        # A temporary image never enters the accurate cache.
        assert owner.cache_size == 0
    finally:
        release.set()
        if subscription is not None:
            owner.mark_stale(subscription)
        _close(owner)


def test_neighbour_preview_never_crosses_a_decode_source() -> None:
    first = _identity(source_time=Time(1, 5))
    second = replace(first, source_presentation_time=Time(2, 5))
    proxy = _proxy_binding(first)
    active = {"binding": proxy}
    owner = TimelineFilmstripOwner(
        decode_source_port=_Port(lambda item, _path: active["binding"])
    )
    try:
        _, _, proxy_deliveries = _await_samples(owner, (_request(first),))
        assert (
            proxy_deliveries[first.source_presentation_time]
            .result.artifact.decode_source_kind
            == FILMSTRIP_DECODE_SOURCE_PROXY
        )
        # Same decode source: a temporary image may borrow the neighbour.
        _, deliveries, finals = _await_samples(
            owner,
            (
                _request(
                    second,
                    progressive=True,
                    tolerance=Time.seconds(2),
                ),
            ),
        )
        borrowed = [
            delivery.result.artifact
            for delivery in deliveries.values()
            if delivery.result.artifact is not None
            and delivery.result.artifact.quality
            is TimelineFilmstripSampleQuality.NEIGHBOUR_PREVIEW
        ]
        assert borrowed, "a same-source neighbour image should fill the cell"
        assert all(
            artifact.decode_source_kind == FILMSTRIP_DECODE_SOURCE_PROXY
            for artifact in borrowed
        )
        final = finals[second.source_presentation_time].result.artifact
        assert final is not None and not final.is_preview

        # Another decode source may never lend pixels to this one.
        third = replace(first, source_presentation_time=Time(3, 5))
        active["binding"] = None
        _, deliveries, finals = _await_samples(
            owner,
            (
                _request(
                    third,
                    progressive=True,
                    tolerance=Time.seconds(2),
                ),
            ),
        )
        assert not [
            delivery.result.artifact
            for delivery in deliveries.values()
            if delivery.result.artifact is not None
            and delivery.result.artifact.quality
            is TimelineFilmstripSampleQuality.NEIGHBOUR_PREVIEW
        ], "a proxy image leaked into an original-bound cell"
        final = finals[third.source_presentation_time].result.artifact
        assert final is not None
        assert final.decode_source_kind == FILMSTRIP_DECODE_SOURCE_ORIGINAL
    finally:
        _close(owner)


def test_unreadable_proxy_falls_back_to_the_original_media(tmp_path) -> None:
    identity = _identity()
    missing = tmp_path / "missing-proxy.mp4"
    proxy = _proxy_binding(
        identity,
        proxy_path=_PROXY_FIXTURE,
    )
    proxy = replace(
        proxy,
        source_identity="proxy:test-binding:missing",
        decode_file=replace(
            proxy.decode_file,
            path=missing,
        ),
    )
    owner = TimelineFilmstripOwner(
        decode_source_port=_Port(lambda item, _path: proxy)
    )
    try:
        _, deliveries, finals = _await_samples(
            owner, (_request(identity),)
        )
        artifact = finals[identity.source_presentation_time].result.artifact
        assert artifact is not None, "a broken proxy must never blank a cell"
        assert artifact.decode_source_kind == FILMSTRIP_DECODE_SOURCE_ORIGINAL
        assert (
            artifact.decode_source.fallback_reason
            == FILMSTRIP_PROXY_DECODE_FAILED_REASON
        )
        statistics = owner.decode_source_statistics()
        assert statistics["proxy_decode_failures"] == 1
        assert statistics["original_accurate_samples"] == 1
        assert statistics["proxy_accurate_samples"] == 0
        # No temporary image may impersonate the failed proxy either.
        assert all(
            delivery.result.artifact is None
            or delivery.result.artifact.decode_source_kind
            != FILMSTRIP_DECODE_SOURCE_PROXY
            for delivery in deliveries.values()
        )
    finally:
        _close(owner)


def test_replaced_proxy_payload_is_a_miss_and_never_publishes_proxy_pixels(
    tmp_path,
) -> None:
    identity = _identity()
    proxy_path = tmp_path / "proxy-payload.mp4"
    proxy_path.write_bytes(_PROXY_FIXTURE.read_bytes())
    proxy = _proxy_binding(identity, proxy_path=proxy_path)
    owner = TimelineFilmstripOwner(
        decode_source_port=_Port(lambda item, _path: proxy)
    )
    try:
        _, deliveries, finals = _await_samples(owner, (_request(identity),))
        first = finals[identity.source_presentation_time].result.artifact
        assert first is not None
        assert first.decode_source_kind == FILMSTRIP_DECODE_SOURCE_PROXY
        # Replace the payload behind the (already verified) binding.
        stat_result = proxy_path.stat()
        os.utime(
            proxy_path,
            ns=(stat_result.st_atime_ns, stat_result.st_mtime_ns + 1_000_000),
        )
        _, deliveries, finals = _await_samples(owner, (_request(identity),))
        artifact = finals[identity.source_presentation_time].result.artifact
        assert artifact is not None, "a replaced proxy must not blank the cell"
        assert artifact.decode_source_kind == FILMSTRIP_DECODE_SOURCE_ORIGINAL
        assert (
            artifact.decode_source.fallback_reason
            == FILMSTRIP_PROXY_DECODE_FAILED_REASON
        )
        assert artifact.rgb_bytes != first.rgb_bytes
        assert all(
            delivery.result.artifact is None
            or delivery.result.artifact.decode_source_kind
            != FILMSTRIP_DECODE_SOURCE_PROXY
            for delivery in deliveries.values()
        )
    finally:
        _close(owner)


def test_disk_cache_stays_isolated_between_original_and_proxy(tmp_path) -> None:
    identity = _identity()
    cache_directory = tmp_path / "filmstrip-cache"
    proxy = _proxy_binding(identity)
    proxy_owner = TimelineFilmstripOwner(
        disk_cache_directory=cache_directory,
        max_disk_cache_bytes=8 * 1024 * 1024,
        decode_source_port=_Port(lambda item, _path: proxy),
    )
    try:
        _, _, deliveries = _await_samples(proxy_owner, (_request(identity),))
        artifact = deliveries[identity.source_presentation_time].result.artifact
        assert artifact is not None
        assert proxy_owner.disk_cache_write_count == 1
        entries, _bytes = proxy_owner.disk_cache_usage()
        assert entries == 1
    finally:
        _close(proxy_owner)

    # A reopened owner bound to the same proxy restores the derived pixels.
    proxy_again = TimelineFilmstripOwner(
        disk_cache_directory=cache_directory,
        max_disk_cache_bytes=8 * 1024 * 1024,
        decode_source_port=_Port(lambda item, _path: proxy),
    )
    try:
        _, _, deliveries = _await_samples(proxy_again, (_request(identity),))
        restored = deliveries[identity.source_presentation_time].result.artifact
        assert restored is not None
        assert restored.decode_source_kind == FILMSTRIP_DECODE_SOURCE_PROXY
        assert proxy_again.disk_cache_hit_count == 1
        assert proxy_again.decoder_open_count == 0
    finally:
        _close(proxy_again)

    # The very same sample identity decoded from the original media is a miss.
    original_owner = TimelineFilmstripOwner(
        disk_cache_directory=cache_directory,
        max_disk_cache_bytes=8 * 1024 * 1024,
    )
    try:
        _, _, deliveries = _await_samples(original_owner, (_request(identity),))
        artifact = deliveries[identity.source_presentation_time].result.artifact
        assert artifact is not None
        assert artifact.decode_source_kind == FILMSTRIP_DECODE_SOURCE_ORIGINAL
        assert original_owner.disk_cache_hit_count == 0
        assert original_owner.decoder_open_count == 1
        assert original_owner.disk_cache_write_count == 1
        entries, _bytes = original_owner.disk_cache_usage()
        assert entries == 2
    finally:
        _close(original_owner)


def test_loaded_region_returns_from_cache_for_both_decode_sources(
    tmp_path,
) -> None:
    identity = _identity()
    proxy = _proxy_binding(identity)
    cache_directory = tmp_path / "filmstrip-cache-hit"
    for port, expected in (
        (None, FILMSTRIP_DECODE_SOURCE_ORIGINAL),
        (_Port(lambda item, _path: proxy), FILMSTRIP_DECODE_SOURCE_PROXY),
    ):
        owner = TimelineFilmstripOwner(
            disk_cache_directory=cache_directory,
            max_disk_cache_bytes=8 * 1024 * 1024,
            decode_source_port=port,
        )
        try:
            _await_samples(owner, (_request(identity),))
            opens = owner.decoder_open_count
            _, _, deliveries = _await_samples(owner, (_request(identity),))
            artifact = deliveries[identity.source_presentation_time].result.artifact
            assert artifact is not None
            assert artifact.decode_source_kind == expected
            assert owner.memory_cache_hit_count == 1
            assert owner.decoder_open_count == opens
        finally:
            _close(owner)
