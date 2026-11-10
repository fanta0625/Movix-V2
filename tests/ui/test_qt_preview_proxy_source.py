"""Preview decodes from the resolved original or proxy source.

The resolver decides the physical file; the Program demand, transform, effects,
colour, transition and Export are untouched. The executor-owned GOP frame cache
answers an exact repeated demand byte-identically and is isolated by source
identity, media revision, decode-source kind and raster scale.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path

import pytest

from movix.app import (
    DecodeFallbackReason,
    DecodeSourceDecision,
    DecodeSourceKind,
    DecodeStreamRequest,
    RuntimeDecodeSourceResolver,
)
from movix.core import (
    ClipBlendMode,
    ClipTransform,
    ContainerStreamBinding,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    StreamKind,
    Time,
    VideoDisplayTransform,
)
from movix.media import (
    ProxyBinding,
    ProxyMediaFacts,
    ProxyMediaOwner,
    ProxySpec,
    publish_proxy_metadata,
)
from movix.media._native import load_native_module
from movix.ui.preview import PreviewLayerRequest
from movix.ui.qt.real_media import (
    PyAVVideoDecoderAdapter,
    _resolve_decode_source,
    encode_native_video_demand,
    encode_native_video_layer,
)

PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
NATIVE_AVAILABLE = importlib.util.find_spec("movix._native") is not None
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"
FIXTURE = MEDIA_ROOT / "preview_25fps.mp4"

native_required = pytest.mark.skipif(
    not (PYAV_AVAILABLE and NATIVE_AVAILABLE),
    reason="native Preview executor or PyAV is not available",
)


def _facts(
    *,
    width: int,
    height: int,
    duration: Fraction = Fraction(2),
    frame_count: int = 50,
    display_transform: str = "rotate-0",
) -> ProxyMediaFacts:
    return ProxyMediaFacts(
        presentation_start=Fraction(0),
        duration=duration,
        frame_rate_mode="constant",
        declared_frame_rate=Fraction(25),
        frame_count=frame_count,
        display_transform=display_transform,
        pixel_aspect_ratio=Fraction(1),
        color_primaries=None,
        color_transfer=None,
        color_matrix=None,
        color_range=None,
        coded_width=width,
        coded_height=height,
    )


def _publish_proxy(
    owner: ProxyMediaOwner,
    revision: str = "rev-a",
    *,
    proxy_raster: tuple[int, int] = (160, 96),
    original_raster: tuple[int, int] = (3840, 2160),
) -> ProxyBinding:
    binding = ProxyBinding(FIXTURE, revision, ProxySpec())
    plan = owner.plan(binding)
    assert plan is not None
    plan.target_path.parent.mkdir(parents=True, exist_ok=True)
    plan.target_path.write_bytes(b"proxy-payload")
    publish_proxy_metadata(
        plan,
        facts=_facts(width=proxy_raster[0], height=proxy_raster[1]),
        original_facts=_facts(
            width=original_raster[0], height=original_raster[1]
        ),
    )
    return binding


def _stream_request(
    *,
    revision: str = "rev-a",
    required_start: Fraction | None = None,
) -> DecodeStreamRequest:
    return DecodeStreamRequest(
        asset_id="asset-1",
        original_path=FIXTURE,
        media_revision=revision,
        container_stream_index=0,
        format_stream_id=None,
        coded_width=3840,
        coded_height=2160,
        pixel_aspect_ratio=Fraction(1),
        required_start=required_start,
    )


def _media_target() -> LocalSemanticMediaTarget:
    flavor = (
        MediaPathFlavor.WINDOWS
        if os.name == "nt"
        else MediaPathFlavor.POSIX
    )
    return LocalSemanticMediaTarget(
        flavor,
        str(FIXTURE.resolve()).replace("\\", "/"),
    )


def _layer(*, source_index: int = 5) -> PreviewLayerRequest:
    seconds = Fraction(source_index, 25)
    return PreviewLayerRequest(
        track_id="track-1",
        clip_id="clip-1",
        element_id="element-1",
        asset_id="asset-1",
        stream_id="stream-1",
        media_target=_media_target(),
        binding=ContainerStreamBinding(0, StreamKind.VIDEO),
        source_revision=1,
        source_time=Time.seconds(seconds),
        sample_time=Time.seconds(seconds),
        source_frame=source_index,
        display_transform=VideoDisplayTransform(),
        transform=ClipTransform(),
        opacity=Fraction(1),
        blend_mode=ClipBlendMode.NORMAL,
        window_sample=None,
        source_pixel_aspect_ratio=Fraction(1),
    )


@native_required
def test_layer_encodes_the_resolved_proxy_source(tmp_path: Path) -> None:
    module = load_native_module()
    owner = ProxyMediaOwner(tmp_path / "proxies")
    _publish_proxy(owner)
    resolver = RuntimeDecodeSourceResolver(owner)
    layer = _layer()
    canvas = ProgramCanvas(160, 96, Fraction(1))
    facts = {
        ("asset-1", 0): _facts(
            width=160,
            height=96,
        )
    }
    # The facts above describe the small fixture; bind through the resolver with
    # the 4K trigger raster the real observation would report.
    original = encode_native_video_layer(module, layer, canvas=canvas)
    assert Path(original.media_path) == FIXTURE.resolve()
    assert original.decode_source_kind == "original"

    proxy_source = _resolve_decode_source(
        layer,
        resolver=resolver,
        facts={
            ("asset-1", 0): _facts(width=160, height=96),
        },
    )
    assert proxy_source is None  # below the 4K trigger: never proxied
    del facts

    resolved = resolver.bind(_stream_request(required_start=Fraction(0)))
    assert resolved.is_proxy
    proxied = encode_native_video_layer(
        module,
        layer,
        canvas=canvas,
        decode_source=resolved,
    )
    assert Path(proxied.media_path) == resolved.path
    assert proxied.media_path != original.media_path
    assert proxied.decode_source_kind == "proxy"
    assert proxied.asset_id == original.asset_id
    # Only the decode source changed: every Program value is identical.
    assert proxied.clip_id == original.clip_id
    assert proxied.canvas_width_pixels == original.canvas_width_pixels
    assert proxied.opacity_num == original.opacity_num


@native_required
def test_demand_without_a_proxy_still_decodes_the_original(
    tmp_path: Path,
) -> None:
    module = load_native_module()
    owner = ProxyMediaOwner(tmp_path / "proxies")
    resolver = RuntimeDecodeSourceResolver(owner)
    layer = _layer()
    demand = encode_native_video_demand(
        module,
        _request_object([layer]),
        decode_source_resolver=resolver,
        decode_source_facts={},
    )
    assert demand.video.decode_source_kind == "original"
    # No smaller physical raster: the decoded raster is the admitted one.
    assert demand.video.source_logical_width_pixels is None
    assert demand.video.source_logical_height_pixels is None


def _decode_facts(width: int, height: int) -> object:
    """The admitted stream facts one runtime demand would carry."""

    from movix.app import DecodeStreamFacts

    return DecodeStreamFacts(
        asset_id="asset-1",
        media_revision="rev-a",
        container_stream_index=0,
        format_stream_id=None,
        coded_width=width,
        coded_height=height,
        pixel_aspect_ratio=Fraction(1),
        display_rotation_degrees_cw=0,
        mirrored_horizontally=False,
        color_primaries=None,
        color_transfer=None,
        color_matrix=None,
        color_range=None,
        presentation_start=Fraction(0),
        duration=Fraction(2),
        frame_rate_mode="constant",
        declared_frame_rate=Fraction(25),
    )


@native_required
def test_demand_reports_the_typed_fallback_that_answered_it(
    tmp_path: Path,
) -> None:
    """The delivery provenance carries the resolver's typed per-demand answer.

    A delivery can be attributed ("decoded from the original because no verified
    proxy was available") without re-resolving it and without a per-frame log.
    """

    module = load_native_module()
    owner = ProxyMediaOwner(tmp_path / "proxies")
    resolver = RuntimeDecodeSourceResolver(owner)
    layer = _layer()
    facts = {("asset-1", 0): _decode_facts(5120, 2880)}
    fallback_sources: list = []
    demand = encode_native_video_demand(
        module,
        _request_object([layer]),
        decode_source_resolver=resolver,
        decode_source_facts=facts,
        on_decode_sources=fallback_sources.append,
    )
    assert demand.video.decode_source_kind == "original"
    (source,) = fallback_sources[0]
    assert source.kind is DecodeSourceKind.ORIGINAL
    assert source.decision is DecodeSourceDecision.ORIGINAL_FALLBACK
    assert source.fallback_reason is DecodeFallbackReason.PROXY_UNAVAILABLE
    assert source.decode_source_identity.startswith("original:")

    # A verified proxy reports its own decision and physical binding identity.
    _publish_proxy(
        owner,
        proxy_raster=(1280, 720),
        original_raster=(5120, 2880),
    )
    proxy_sources: list = []
    proxied = encode_native_video_demand(
        module,
        _request_object([layer]),
        decode_source_resolver=resolver,
        decode_source_facts=facts,
        on_decode_sources=proxy_sources.append,
    )
    assert proxied.video.decode_source_kind == "proxy"
    (proxy_source,) = proxy_sources[0]
    assert proxy_source.kind is DecodeSourceKind.PROXY
    assert proxy_source.decision is DecodeSourceDecision.PROXY
    assert proxy_source.fallback_reason is None
    assert proxy_source.decode_source_identity.startswith("proxy:")


@native_required
def test_demand_carries_the_admitted_raster_of_a_smaller_proxy(
    tmp_path: Path,
) -> None:
    """The native contribution states the admitted raster the proxy decodes for.

    The proxy raster rule fits the displayed size and floors each axis to the
    encoder alignment, so a verified proxy is normally smaller than the original
    coded raster. The Program geometry must stay the admitted one, and the
    executor learns it from the demand rather than from the proxy file.
    """

    module = load_native_module()
    owner = ProxyMediaOwner(tmp_path / "proxies")
    _publish_proxy(
        owner,
        proxy_raster=(1280, 720),
        original_raster=(5120, 2880),
    )
    resolver = RuntimeDecodeSourceResolver(owner)
    layer = _layer()
    demand = encode_native_video_demand(
        module,
        _request_object([layer]),
        decode_source_resolver=resolver,
        decode_source_facts={
            ("asset-1", 0): _decode_facts(5120, 2880),
        },
    )
    video = demand.video
    assert video.decode_source_kind == "proxy"
    assert (video.source_logical_width_pixels, video.source_logical_height_pixels) == (
        5120,
        2880,
    )
    # A proxy that keeps the admitted raster needs no compensation.
    same_raster = encode_native_video_demand(
        module,
        _request_object([layer]),
        decode_source_resolver=resolver,
        decode_source_facts={
            ("asset-1", 0): _decode_facts(1280, 720),
        },
    )
    assert same_raster.video.decode_source_kind == "proxy"
    assert same_raster.video.source_logical_width_pixels is None
    assert same_raster.video.source_logical_height_pixels is None


def _write_downscaled_proxy(
    source: Path,
    target: Path,
    *,
    width: int,
    height: int,
) -> None:
    """Re-encode one fixture at a smaller raster, like a generated proxy."""

    import av

    target.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(source)) as source_container:
        source_stream = source_container.streams.video[0]
        with av.open(str(target), mode="w", format="mp4") as target_container:
            target_stream = target_container.add_stream("mpeg4", rate=25)
            target_stream.width = width
            target_stream.height = height
            target_stream.pix_fmt = "yuv420p"
            for index, frame in enumerate(
                source_container.decode(source_stream)
            ):
                scaled = frame.reformat(
                    width=width,
                    height=height,
                    format="yuv420p",
                )
                scaled.pts = index
                scaled.time_base = Fraction(1, 25)
                for packet in target_stream.encode(scaled):
                    target_container.mux(packet)
            for packet in target_stream.encode():
                target_container.mux(packet)


def _content_bbox(
    payload: bytes,
    width: int,
    height: int,
) -> tuple[int, int, int, int]:
    """Inclusive bounding box of the pixels that differ from the black canvas."""

    min_x, min_y, max_x, max_y = width, height, -1, -1
    for y in range(height):
        for x in range(width):
            offset = (y * width + x) * 3
            if payload[offset : offset + 3] == b"\x00\x00\x00":
                continue
            min_x = min(min_x, x)
            max_x = max(max_x, x)
            min_y = min(min_y, y)
            max_y = max(max_y, y)
    assert max_x >= 0 and max_y >= 0, "the composition produced no visible content"
    return (min_x, min_y, max_x, max_y)


def _native_video(
    module: object,
    path: Path,
    *,
    logical_raster: tuple[int, int] | None = None,
    decode_source_kind: str = "original",
    canvas: tuple[int, int] = (160, 96),
) -> object:
    return module.NativeExecutionWindowVideo(
        clip_id="clip-1",
        asset_id="asset-1",
        stream_id="stream-1",
        media_path=str(path),
        container_stream_index=0,
        binding_kind="video",
        media_revision=1,
        canvas_width_pixels=canvas[0],
        canvas_height_pixels=canvas[1],
        canvas_pixel_aspect_num=1,
        canvas_pixel_aspect_den=1,
        decode_source_kind=decode_source_kind,
        source_logical_width_pixels=(
            None if logical_raster is None else logical_raster[0]
        ),
        source_logical_height_pixels=(
            None if logical_raster is None else logical_raster[1]
        ),
    )


def _run_composed(
    executor: object,
    module: object,
    video: object,
    *,
    serial: int,
    canvas: tuple[int, int] = (160, 96),
) -> bytes:
    """Submit one single-layer demand and return its composed canvas RGB24."""

    seconds = Fraction(5, 25)
    layer = module.NativeVideoLayerDemand(
        video,
        source_num=seconds.numerator,
        source_den=seconds.denominator,
        sample_num=seconds.numerator,
        sample_den=seconds.denominator,
        source_pixel_aspect_num=1,
        source_pixel_aspect_den=1,
        source_frame=5,
    )
    demand = module.NativeVideoDemand(
        [layer],
        generation=1,
        timeline_id="timeline-1",
        program_num=seconds.numerator,
        program_den=seconds.denominator,
    )
    ready = executor.submit(demand, serial)
    deliveries = [] if ready is None else [ready]
    while not any(
        delivery.kind == "finished" and delivery.serial == serial
        for delivery in deliveries
    ):
        delivery = executor.run_next()
        if delivery is None:
            break
        deliveries.append(delivery)
    frame = None
    for delivery in deliveries:
        if delivery.kind == "error":
            raise AssertionError(f"{delivery.code}: {delivery.message}")
        if delivery.kind == "frame":
            frame = bytes(delivery.payload)
    assert frame is not None, "a demand must deliver one frame"
    assert len(frame) == canvas[0] * canvas[1] * 3
    return frame


@native_required
def test_proxy_raster_keeps_the_program_display_geometry(
    tmp_path: Path,
) -> None:
    """Original and proxy must occupy the same Program rectangle.

    The fixture is a full-frame picture, so the composed canvas is fully covered
    by the source rectangle. A 1/2 proxy that decodes at the same Program
    geometry must cover the same rectangle at equal Clip transform, and only a
    missing admitted raster may reproduce the reported "small picture" defect.
    """

    module = load_native_module()
    proxy_path = tmp_path / "proxy_80x48.mp4"
    _write_downscaled_proxy(FIXTURE, proxy_path, width=80, height=48)
    executor = module.NativeVideoExecutor(1, 1)
    try:
        original = _run_composed(
            executor,
            module,
            _native_video(module, FIXTURE),
            serial=1,
        )
        proxy = _run_composed(
            executor,
            module,
            _native_video(
                module,
                proxy_path,
                logical_raster=(160, 96),
                decode_source_kind="proxy",
            ),
            serial=2,
        )
        uncompensated = _run_composed(
            executor,
            module,
            _native_video(
                module,
                proxy_path,
                decode_source_kind="proxy",
            ),
            serial=3,
        )
    finally:
        executor.close()
    assert _content_bbox(original, 160, 96) == (0, 0, 159, 95)
    assert _content_bbox(proxy, 160, 96) == (0, 0, 159, 95)
    # Without the admitted raster the proxy would be shown at its own raster
    # size in the canvas centre: the defect this test exists for.
    assert _content_bbox(uncompensated, 160, 96) == (40, 24, 119, 71)


@native_required
def test_gop_cache_answers_the_exact_repeated_demand_byte_identically() -> None:
    module = load_native_module()
    executor = module.NativeVideoExecutor(1, 1)
    try:
        first = _run_demand(executor, module, serial=1)
        stats_after_first = _stats(executor)
        second = _run_demand(executor, module, serial=2)
        stats_after_second = _stats(executor)
        assert first.payload == second.payload
        assert first.presentation == second.presentation
        assert stats_after_first["misses"] == 1
        assert stats_after_first["hits"] == 0
        assert stats_after_second["hits"] == 1
        # A hit costs no seek: the exact frame was already decoded.
        assert stats_after_second["seeks"] == stats_after_first["seeks"]
        assert stats_after_second["frames"] == 1
        assert stats_after_second["bytes"] > 0
    finally:
        executor.close()


@native_required
def test_gop_cache_is_isolated_by_decode_source_kind() -> None:
    module = load_native_module()
    executor = module.NativeVideoExecutor(1, 1)
    try:
        _run_demand(executor, module, serial=1, kind="original")
        _run_demand(executor, module, serial=2, kind="proxy")
        stats = _stats(executor)
        # A proxy frame may never answer an original demand (or the reverse).
        assert stats["hits"] == 0
        assert stats["misses"] == 2
        assert stats["frames"] == 2
    finally:
        executor.close()


@native_required
def test_gop_cache_is_isolated_by_media_revision() -> None:
    module = load_native_module()
    executor = module.NativeVideoExecutor(1, 1)
    try:
        _run_demand(executor, module, serial=1, revision=1)
        _run_demand(executor, module, serial=2, revision=2)
        stats = _stats(executor)
        assert stats["hits"] == 0
        assert stats["misses"] == 2
    finally:
        executor.close()


@native_required
def test_gop_cache_is_isolated_by_raster_scale() -> None:
    module = load_native_module()
    executor = module.NativeVideoExecutor(1, 1)
    try:
        _run_demand(executor, module, serial=1, scale=Fraction(1))
        _run_demand(executor, module, serial=2, scale=Fraction(1, 2))
        stats = _stats(executor)
        assert stats["hits"] == 0
        assert stats["misses"] == 2
        assert stats["frames"] == 2
    finally:
        executor.close()


@native_required
def test_closing_the_executor_releases_the_native_cache() -> None:
    module = load_native_module()
    executor = module.NativeVideoExecutor(1, 1)
    _run_demand(executor, module, serial=1)
    assert executor.gop_cache_frames >= 1
    executor.close()
    assert executor.gop_cache_frames == 0
    assert executor.gop_cache_bytes == 0


def _stats(executor: object) -> dict[str, int]:
    return {
        "hits": int(executor.gop_cache_hits),
        "misses": int(executor.gop_cache_misses),
        "evictions": int(executor.gop_cache_evictions),
        "bytes": int(executor.gop_cache_bytes),
        "frames": int(executor.gop_cache_frames),
        "seeks": int(executor.seek_count),
    }


class _Frame:
    __slots__ = ("payload", "presentation")

    def __init__(self, payload: bytes, presentation: Fraction) -> None:
        self.payload = payload
        self.presentation = presentation


def _run_demand(
    executor: object,
    module: object,
    *,
    serial: int,
    kind: str = "original",
    revision: int = 1,
    scale: Fraction = Fraction(1),
    source_index: int = 5,
) -> _Frame:
    demand = _native_demand(
        module,
        kind=kind,
        revision=revision,
        scale=scale,
        source_index=source_index,
    )
    ready = executor.submit(demand, serial)
    deliveries = []
    if ready is not None:
        deliveries.append(ready)
    # ``run_next`` blocks until the next delivery arrives, exactly like the
    # production worker loop, so read until this serial's terminal delivery.
    while not any(
        delivery.kind == "finished" and delivery.serial == serial
        for delivery in deliveries
    ):
        delivery = executor.run_next()
        if delivery is None:
            break
        deliveries.append(delivery)
    frame = None
    for delivery in deliveries:
        if delivery.kind == "error":
            raise AssertionError(f"{delivery.code}: {delivery.message}")
        if delivery.kind == "frame":
            frame = _Frame(
                bytes(delivery.payload),
                Fraction(
                    delivery.presentation_num,
                    delivery.presentation_den,
                ),
            )
    assert frame is not None, "a demand must deliver one frame"
    return frame


def _native_demand(
    module: object,
    *,
    kind: str,
    revision: int,
    scale: Fraction,
    source_index: int,
) -> object:
    video = module.NativeExecutionWindowVideo(
        clip_id="clip-1",
        asset_id="asset-1",
        stream_id="stream-1",
        media_path=str(FIXTURE),
        container_stream_index=0,
        binding_kind="video",
        media_revision=revision,
        canvas_width_pixels=160,
        canvas_height_pixels=96,
        canvas_pixel_aspect_num=1,
        canvas_pixel_aspect_den=1,
        decode_source_kind=kind,
    )
    seconds = Fraction(source_index, 25)
    layer = module.NativeVideoLayerDemand(
        video,
        source_num=seconds.numerator,
        source_den=seconds.denominator,
        sample_num=seconds.numerator,
        sample_den=seconds.denominator,
        source_pixel_aspect_num=1,
        source_pixel_aspect_den=1,
        source_frame=source_index,
    )
    return module.NativeVideoDemand(
        [layer],
        generation=1,
        timeline_id="timeline-1",
        program_num=seconds.numerator,
        program_den=seconds.denominator,
        preview_scale_num=scale.numerator,
        preview_scale_den=scale.denominator,
    )


def _request_object(layers: list[PreviewLayerRequest]) -> object:
    from movix.ui.preview import PreviewRequest

    return PreviewRequest(
        generation=1,
        timeline_id="timeline-1",
        timeline_time=Time.seconds(Fraction(5, 25)),
        layers=tuple(layers),
        canvas=ProgramCanvas(160, 96, Fraction(1)),
        raster_scale=Fraction(1),
    )


def _probe_facts(path: Path) -> ProxyMediaFacts:
    from movix.media import CadenceProbeMode, probe_local_media
    from movix.media.proxy import proxy_facts_from_probe

    probe = probe_local_media(path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    return proxy_facts_from_probe(probe)


@native_required
def test_adapter_resubmits_the_same_demand_after_the_source_switches(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A proxy becoming ready re-submits an identical demand exactly once.

    The Program demand is unchanged (same layers, times, canvas and tier), so
    only the runtime decode-source epoch can turn it into new work. The new
    serial is submitted before the old frame can be dropped, so the switch never
    leaves the monitor without a picture.
    """

    import shutil

    from movix.app import DecodeStreamFacts
    from movix.media import ProxyBinding, ProxyMediaOwner, ProxySpec

    original = tmp_path / "original.mp4"
    proxy = tmp_path / "proxy.mp4"
    shutil.copyfile(FIXTURE, original)
    shutil.copyfile(FIXTURE, proxy)
    owner = ProxyMediaOwner(tmp_path / "proxies")
    resolver = RuntimeDecodeSourceResolver(owner)
    binding = ProxyBinding(original, "rev-a", ProxySpec())
    facts = _probe_facts(original)
    stream_facts = DecodeStreamFacts(
        asset_id="test-asset",
        media_revision="rev-a",
        container_stream_index=0,
        format_stream_id=None,
        coded_width=3840,
        coded_height=2160,
        pixel_aspect_ratio=facts.pixel_aspect_ratio,
        display_rotation_degrees_cw=0,
        mirrored_horizontally=False,
        color_primaries=facts.color_primaries,
        color_transfer=facts.color_transfer,
        color_matrix=facts.color_matrix,
        color_range=facts.color_range,
        presentation_start=facts.presentation_start,
        duration=facts.duration,
        frame_rate_mode=facts.frame_rate_mode,
        declared_frame_rate=facts.declared_frame_rate,
    )
    from tests.ui.test_qt_real_media import (
        _Recorder,
        _request as _preview_request,
        _wait_for,
    )

    adapter = PyAVVideoDecoderAdapter(
        decode_source_resolver=resolver,
    )
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.set_decode_source_facts({("test-asset", 0): stream_facts})
        request = _preview_request(
            "preview_25fps.mp4",
            1,
            media_path=original,
        )
        adapter.request(request)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        serial_after_first = adapter._latest_serial
        epoch_before = resolver.epoch

        # Publish a verified proxy of the same original revision.
        plan = owner.plan(binding)
        assert plan is not None
        plan.target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(proxy, plan.target_path)
        publish_proxy_metadata(
            plan,
            facts=_probe_facts(plan.target_path),
            original_facts=facts,
        )
        decision = resolver.bind(_request_stream(stream_facts, original))
        assert decision.is_proxy
        assert resolver.epoch > epoch_before

        # The same Program demand now becomes new work for the new source.
        adapter.request(request)
        assert adapter._latest_serial == serial_after_first + 1
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        assert not recorder.errors
        # Both frames are the same Program picture: the switch never blanks.
        assert (
            recorder.frames[0].image.size() == recorder.frames[1].image.size()
        )
        assert adapter.gop_cache_stats["misses"] >= 1
        # The proxy is a different physical source, so a second bound session
        # was opened: the switch really changed the decoded file.
        assert adapter.sessions_opened >= 2
    finally:
        adapter.close()


@native_required
def test_a_refreshed_demand_resolves_the_new_source_without_an_epoch_bump(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The explicit refresh is what makes a just-finished proxy usable.

    Nothing has bound the new source yet when a proxy generation finishes, so
    the resolver epoch is still the old one and a value-identical demand is
    normally de-duplicated. A refresh must still resolve and encode it again
    against the new source instead of reusing the previous file's encoding.
    """

    import shutil

    from movix.app import DecodeStreamFacts
    from movix.media import ProxyBinding, ProxyMediaOwner, ProxySpec

    original = tmp_path / "original.mp4"
    proxy = tmp_path / "proxy.mp4"
    shutil.copyfile(FIXTURE, original)
    shutil.copyfile(FIXTURE, proxy)
    owner = ProxyMediaOwner(tmp_path / "proxies")
    resolver = RuntimeDecodeSourceResolver(owner)
    binding = ProxyBinding(original, "rev-a", ProxySpec())
    facts = _probe_facts(original)
    stream_facts = DecodeStreamFacts(
        asset_id="test-asset",
        media_revision="rev-a",
        container_stream_index=0,
        format_stream_id=None,
        coded_width=3840,
        coded_height=2160,
        pixel_aspect_ratio=facts.pixel_aspect_ratio,
        display_rotation_degrees_cw=0,
        mirrored_horizontally=False,
        color_primaries=facts.color_primaries,
        color_transfer=facts.color_transfer,
        color_matrix=facts.color_matrix,
        color_range=facts.color_range,
        presentation_start=facts.presentation_start,
        duration=facts.duration,
        frame_rate_mode=facts.frame_rate_mode,
        declared_frame_rate=facts.declared_frame_rate,
    )
    from tests.ui.test_qt_real_media import (
        _Recorder,
        _request as _preview_request,
        _wait_for,
    )

    adapter = PyAVVideoDecoderAdapter(
        decode_source_resolver=resolver,
    )
    recorder = _Recorder()
    recorder.attach(adapter)
    try:
        adapter.set_decode_source_facts({("test-asset", 0): stream_facts})
        request = _preview_request(
            "preview_25fps.mp4",
            1,
            media_path=original,
        )
        adapter.request(request)
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 1)
        serial_after_first = adapter._latest_serial
        epoch_before = resolver.epoch
        assert (
            recorder.frames[0].frame.decode_sources[0].kind
            is DecodeSourceKind.ORIGINAL
        )

        # Publish a verified proxy, but bind nothing: the epoch is unchanged.
        plan = owner.plan(binding)
        assert plan is not None
        plan.target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(proxy, plan.target_path)
        publish_proxy_metadata(
            plan,
            facts=_probe_facts(plan.target_path),
            original_facts=facts,
        )
        assert resolver.epoch == epoch_before

        adapter.request_refreshed(request)
        assert adapter._latest_serial == serial_after_first + 1
        assert _wait_for(qt_application, lambda: len(recorder.frames) == 2)
        assert not recorder.errors
        # The refresh really re-resolved the same demand onto the new source.
        source = recorder.frames[1].frame.decode_sources[0]
        assert source.kind is DecodeSourceKind.PROXY
        assert source.decision is DecodeSourceDecision.PROXY
        assert source.fallback_reason is None
        assert resolver.epoch > epoch_before
        # Same Program picture, so the switch never blanks the monitor.
        assert (
            recorder.frames[0].image.size() == recorder.frames[1].image.size()
        )
    finally:
        adapter.close()


def test_adapter_deduplicates_a_live_demand_until_the_source_epoch_changes(
    qt_application: object,
) -> None:
    """Only a changed decode-source epoch re-submits a value-identical demand."""

    class _StubThread:
        def __init__(self) -> None:
            self.serials: list[int] = []
            self.facts: object = None
            self._epoch = 0

        @property
        def decode_source_epoch(self) -> int:
            return self._epoch

        def set_decode_source_facts(self, facts: object) -> None:
            self.facts = facts

        def submit(self, request: object, serial: int) -> None:
            self.serials.append(serial)

        def submit_prepared(self, request: object, serial: int) -> None:
            self.serials.append(serial)

    adapter = PyAVVideoDecoderAdapter()
    stub = _StubThread()
    original_thread = adapter._thread
    adapter._thread = stub
    try:
        from tests.ui.test_qt_real_media import _request as _preview_request

        request = _preview_request("preview_25fps.mp4", 1)
        adapter.request(request)
        adapter.request(request)
        assert stub.serials == [1]
        # A proxy becoming ready bumps the epoch: the same demand is new work.
        stub._epoch = 1
        adapter.request(request)
        assert stub.serials == [1, 2]
        assert adapter.decode_source_epoch == 1
    finally:
        adapter._thread = original_thread
        adapter.close()


def _request_stream(
    stream_facts: object,
    original: Path,
) -> DecodeStreamRequest:
    return stream_facts.request(original_path=original)



# -- Media Panel status follows the real decode-source decision --------------

def _proxy_project(tmp_path: Path) -> Path:
    """One fully verified Asset whose baseline matches its real observation."""

    from movix.core import FrameRate, StreamKind, Time, TrackKind, VideoStream
    from movix.media import (
        CadenceProbeMode,
        MediaLocationObservation,
        MediaUriKind,
        import_probed_asset,
        observe_media_target,
        probe_local_media,
    )
    from tests.core.support import make_empty_project
    from tests.ui.support.composite import video_clip

    media_path = (MEDIA_ROOT / "preview_25fps.mp4").resolve()
    target = _media_target()
    location = MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )
    probe = probe_local_media(
        media_path,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    observation = observe_media_target(
        "asset-proxy",
        target,
        location=location,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    confirmed = tuple(
        f"video-stream-{stream.container_stream_index}"
        for stream in probe.streams
        if stream.kind is StreamKind.VIDEO
    )
    project = make_empty_project(
        name="Proxy media panel workspace",
        project_id="proxy-media-panel-workspace",
        edit_rate=FrameRate(25, 1),
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-proxy",
        name="asset-proxy",
        semantic_media_target=target,
        expected_media_baseline=observation.revision_signature,
        confirmed_stream_ids=confirmed,
    )
    stream = next(
        value
        for value in asset.streams
        if isinstance(value, VideoStream) and value.binding is not None
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "v1",
        video_clip(
            "clip-proxy",
            "asset-proxy",
            stream.id,
            duration=Time.seconds(2),
            timeline_start=Time.zero(),
        ),
    )
    path = tmp_path / "proxy-media-panel.movix"
    project.save_json(path)
    return path


def _force_proxy_mode(window) -> None:
    """Force the session proxy mode of the fixture Asset through its runtime.

    The fixture is a small, cheap source, so the import prediction would not ask
    for a proxy; ``force`` is the product path that overrides the prediction and
    still exercises the real scheduler, resolver and Preview adapter.
    """

    runtime = window._current_runtime().media_panel_runtime
    runtime._proxy_mode_requested(("asset-proxy",), "force")


def _open_proxy_workspace(
    qt_application,
    project_path: Path,
    *,
    encoder=None,
    force_proxy: bool = True,
):
    from movix.app import ProxyGenerationScheduler, Workspace
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    workspace = Workspace(
        _proxy_cache_directory=project_path.parent / "proxies"
    )
    if encoder is not None:
        workspace._proxy_generation_scheduler = ProxyGenerationScheduler(
            workspace.proxy_generation_scheduler.proxy_owner,
            encoder=encoder,
        )
    window = WorkspaceWindow(workspace=workspace)
    window.resize(1_600, 900)
    assert window.open_project(project_path) is not None
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    if force_proxy:
        runtime = window._current_runtime().media_panel_runtime
        driver.wait_for(
            lambda: runtime._proxy_context_for(
                next(
                    asset
                    for asset in runtime._project.assets
                    if asset.id == "asset-proxy"
                )
            )
            is not None,
            description="media observation to reach the Media Panel",
            timeout_ms=30_000,
        )
        _force_proxy_mode(window)
    return window, driver


def _proxy_row(window, asset_id: str = "asset-proxy"):
    panel = window._current_runtime().media_panel_runtime.panel
    return next(
        projection
        for projection in panel.projections
        if projection.asset_id == asset_id
    )


def _bind_decode_source(window, media_path: Path):
    from movix.app.runtime_decode_source import decode_stream_facts

    from tests.ui.test_qt_timeline_filmstrip_proxy_semantic import _observe

    observation = _observe(media_path, asset_id="asset-proxy")
    facts = decode_stream_facts(observation, asset_id="asset-proxy")[0]
    return window._workspace.decode_source_resolver.bind(
        facts.request(
            original_path=media_path,
            required_start=Fraction(0),
        )
    )


def _project_state(window):
    from movix.core import create_project_semantic_snapshot

    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    observation = session.observe()
    return (
        create_project_semantic_snapshot(observation.project),
        observation.editing.history,
        observation.state.project_revision,
        observation.state.is_dirty,
    )


def _close_proxy_window(window, qt_application) -> None:
    try:
        from tests.ui.support import WorkspaceDriver

        WorkspaceDriver(
            window, application=qt_application
        ).close_tab_with_discard(0)
    finally:
        qt_application.processEvents()


def _blocking_encoder(started, release):
    from movix.media import PROXY_GENERATION_CANCELLED, ProxyGenerationError

    def encoder(plan, cancel) -> None:
        del plan
        started.set()
        while not release.is_set() and not cancel.is_set():
            release.wait(0.01)
        raise ProxyGenerationError(PROXY_GENERATION_CANCELLED)

    return encoder


def _failing_encoder():
    from movix.media import (
        PROXY_GENERATION_ENCODE_FAILED,
        ProxyGenerationError,
    )

    def encoder(plan, cancel) -> None:
        del plan, cancel
        raise ProxyGenerationError(PROXY_GENERATION_ENCODE_FAILED)

    return encoder


def test_media_panel_reports_a_ready_proxy_that_preview_actually_uses(
    qt_application,
    tmp_path: Path,
) -> None:
    media_path = (MEDIA_ROOT / "preview_25fps.mp4").resolve()
    project_path = _proxy_project(tmp_path)
    window = None
    try:
        window, driver = _open_proxy_workspace(qt_application, project_path)
        before = _project_state(window)
        driver.wait_for(
            lambda: _proxy_row(window).status_token == "proxy_ready",
            description="Media Panel to project the ready proxy",
            observe=lambda: _proxy_row(window).status_text,
            timeout_ms=30_000,
        )
        assert _proxy_row(window).status_text == "Proxy media ready"
        binding = _bind_decode_source(window, media_path)
        assert binding.is_proxy is True
        assert binding.path != media_path
        assert _project_state(window) == before

        broken = _bind_decode_source(window, media_path)
        assert broken.source_kind is binding.source_kind
    finally:
        if window is not None:
            _close_proxy_window(window, qt_application)


def test_ready_proxy_state_does_not_claim_preview_is_using_it(
    qt_application,
    tmp_path: Path,
) -> None:
    """Scheduler READY while the resolver falls back to the original.

    The proxy artefact was verified and published once, so the scheduler keeps
    reporting READY. Deleting the payload makes the resolver fall back to the
    original media for the same demand. The Media Panel may say the proxy is
    ready, but it must never say Preview is using it.
    """

    from movix.app import ProxyWorkState
    from tests.ui.test_qt_timeline_filmstrip_proxy_semantic import (
        _proxy_binding,
    )

    media_path = (MEDIA_ROOT / "preview_25fps.mp4").resolve()
    project_path = _proxy_project(tmp_path)
    window = None
    try:
        window, driver = _open_proxy_workspace(qt_application, project_path)
        before = _project_state(window)
        driver.wait_for(
            lambda: _proxy_row(window).status_token == "proxy_ready",
            description="Media Panel to project the ready proxy",
            observe=lambda: _proxy_row(window).status_text,
            timeout_ms=30_000,
        )
        assert _proxy_row(window).status_text == "Proxy media ready"
        scheduler = window._workspace.proxy_generation_scheduler
        assert scheduler.status("asset-proxy").state is ProxyWorkState.READY
        assert _bind_decode_source(window, media_path).is_proxy is True

        # The payload stays open in the Preview decoder on Windows, so the
        # derived metadata is removed instead: the owner re-reads it on every
        # record lookup and the resolver then falls back to the original.
        plan = scheduler.proxy_owner.plan(_proxy_binding(media_path))
        assert plan is not None and plan.metadata_path.exists()
        plan.metadata_path.unlink()
        window._current_runtime().media_panel_runtime.refresh_media_status()
        driver.process_events()

        # The scheduler status did not change; the resolver did.
        assert scheduler.status("asset-proxy").state is ProxyWorkState.READY
        fallback = _bind_decode_source(window, media_path)
        assert fallback.is_proxy is False
        assert fallback.path == media_path
        assert fallback.fallback_reason is not None
        assert _proxy_row(window).status_text == "Proxy media ready"
        assert _proxy_row(window).status_text != "Preview uses proxy media"
        assert _project_state(window) == before
    finally:
        if window is not None:
            _close_proxy_window(window, qt_application)


def test_media_panel_reports_generation_while_preview_decodes_the_original(
    qt_application,
    tmp_path: Path,
) -> None:
    from threading import Event

    media_path = (MEDIA_ROOT / "preview_25fps.mp4").resolve()
    project_path = _proxy_project(tmp_path)
    started = Event()
    release = Event()
    window = None
    try:
        window, driver = _open_proxy_workspace(
            qt_application,
            project_path,
            encoder=_blocking_encoder(started, release),
        )
        before = _project_state(window)
        assert started.wait(30.0)
        driver.wait_for(
            lambda: _proxy_row(window).status_token == "proxy_generating",
            description="Media Panel to project the generating proxy",
            observe=lambda: _proxy_row(window).status_text,
            timeout_ms=30_000,
        )
        assert _proxy_row(window).status_text == "Generating proxy media"
        binding = _bind_decode_source(window, media_path)
        assert binding.is_proxy is False
        assert binding.path == media_path
        assert binding.fallback_reason.value == "proxy_generating"
        assert _project_state(window) == before
    finally:
        release.set()
        if window is not None:
            _close_proxy_window(window, qt_application)


def test_media_panel_reports_a_failed_proxy_and_keeps_the_original(
    qt_application,
    tmp_path: Path,
) -> None:
    media_path = (MEDIA_ROOT / "preview_25fps.mp4").resolve()
    project_path = _proxy_project(tmp_path)
    window = None
    try:
        window, driver = _open_proxy_workspace(
            qt_application,
            project_path,
            encoder=_failing_encoder(),
        )
        before = _project_state(window)
        driver.wait_for(
            lambda: _proxy_row(window).status_token == "proxy_failed",
            description="Media Panel to project the failed proxy",
            observe=lambda: _proxy_row(window).status_text,
            timeout_ms=30_000,
        )
        assert _proxy_row(window).status_text == (
            "Proxy generation failed, using original media"
        )
        binding = _bind_decode_source(window, media_path)
        assert binding.is_proxy is False
        assert binding.path == media_path
        assert binding.fallback_reason.value == "proxy_failed"
        assert _project_state(window) == before
    finally:
        if window is not None:
            _close_proxy_window(window, qt_application)
