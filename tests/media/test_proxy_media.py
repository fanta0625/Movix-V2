"""Runtime proxy media: verified facts, typed state, revision binding, quota.

A proxy is derived runtime media. It never enters the Project, history, dirty,
revision or Export, it is bound to the original media revision and the
generator version, and an invalid, unverified or failed proxy always leaves the
original path in use instead of silently switching product routes.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import json
from pathlib import Path

import pytest

from movix.media import (
    DEFAULT_PROXY_OUTPUT_BOUNDS,
    PROXY_GENERATOR_VERSION,
    PROXY_GENERATION_CANCELLED,
    PROXY_GENERATION_NOT_EQUIVALENT,
    PROXY_MAX_GOP_FRAMES,
    PROXY_RASTER_ALIGNMENT,
    ProxyBinding,
    ProxyGenerationError,
    ProxyMediaFacts,
    ProxyMediaOwner,
    ProxyMetadata,
    ProxyOutputBounds,
    ProxyOutputRaster,
    ProxyRecord,
    ProxySpec,
    ProxyState,
    compare_proxy_facts,
    generate_proxy_media,
    plan_proxy_spec,
    publish_proxy_metadata,
    sha256_file,
)

PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def _facts(
    *,
    start: Fraction = Fraction(0),
    duration: Fraction = Fraction(2),
    frame_count: int = 50,
    width: int = 160,
    height: int = 96,
    frame_rate_mode: str = "constant",
    frame_rate: Fraction = Fraction(25),
    display_transform: str = "rotate-0",
    pixel_aspect_ratio: Fraction = Fraction(1),
    color: tuple[str | None, ...] = (None, None, None, None),
    cadence_complete: bool = True,
) -> ProxyMediaFacts:
    return ProxyMediaFacts(
        presentation_start=start,
        duration=duration,
        frame_rate_mode=frame_rate_mode,
        declared_frame_rate=(
            None if frame_rate_mode != "constant" else frame_rate
        ),
        frame_count=frame_count,
        display_transform=display_transform,
        pixel_aspect_ratio=pixel_aspect_ratio,
        color_primaries=color[0],
        color_transfer=color[1],
        color_matrix=color[2],
        color_range=color[3],
        coded_width=width,
        coded_height=height,
        cadence_complete=cadence_complete,
    )


def _binding(
    tmp_path: Path,
    *,
    revision: str = "rev-a",
    spec: ProxySpec | None = None,
) -> ProxyBinding:
    original = tmp_path / "original_4k.mp4"
    original.write_bytes(b"not really a 4k file")
    return ProxyBinding(
        original,
        revision,
        spec or ProxySpec(),
    )


def _publish(
    owner: ProxyMediaOwner,
    binding: ProxyBinding,
    *,
    payload: bytes = b"proxy-payload",
    facts: ProxyMediaFacts | None = None,
    original_facts: ProxyMediaFacts | None = None,
) -> ProxyMetadata:
    plan = owner.plan(binding)
    assert plan is not None
    plan.target_path.parent.mkdir(parents=True, exist_ok=True)
    plan.target_path.write_bytes(payload)
    return publish_proxy_metadata(
        plan,
        facts=facts or _facts(width=1280, height=720),
        original_facts=original_facts or _facts(),
    )


def test_proxy_spec_is_a_bounded_box_not_a_fixed_720p_raster() -> None:
    """Every source keeps its own aspect ratio inside one bounded box.

    A fixed 720p height would stretch portrait and ultra-wide media and would
    upscale small ones; the box scales by the source's own displayed size.
    """

    assert DEFAULT_PROXY_OUTPUT_BOUNDS == ProxyOutputBounds(1280, 720)
    landscape = plan_proxy_spec(3840, 2160)
    assert landscape.spec is not None
    assert landscape.output_raster == ProxyOutputRaster(1280, 720)
    assert landscape.spec.gop_frames <= PROXY_MAX_GOP_FRAMES
    assert landscape.spec.generator_version == PROXY_GENERATOR_VERSION
    # The real, non-standard 3840x2088 screen recording: not standard UHD, and
    # still proxied at its own aspect ratio.
    assert plan_proxy_spec(3840, 2088).output_raster == ProxyOutputRaster(
        1280, 696
    )
    portrait = plan_proxy_spec(1080, 1920)
    assert portrait.output_raster == ProxyOutputRaster(404, 720)
    # A rotated landscape source is fitted by its *displayed* size.
    rotated = plan_proxy_spec(1920, 1080, rotation_degrees_cw=90)
    assert rotated.output_raster == ProxyOutputRaster(720, 404)
    ultra_wide = plan_proxy_spec(5120, 1440)
    assert ultra_wide.output_raster == ProxyOutputRaster(1280, 360)
    # A source that already fits is never upscaled.
    small = plan_proxy_spec(640, 480)
    assert small.output_raster == ProxyOutputRaster(640, 480)
    # Odd dimensions are floored to the encoder alignment, never stretched.
    odd = plan_proxy_spec(641, 481)
    assert odd.output_raster == ProxyOutputRaster(640, 480)
    for plan in (landscape, portrait, rotated, ultra_wide, small, odd):
        raster = plan.output_raster
        assert raster is not None
        assert raster.width % PROXY_RASTER_ALIGNMENT == 0
        assert raster.height % PROXY_RASTER_ALIGNMENT == 0


def test_unencodable_source_rasters_carry_a_typed_rejection() -> None:
    rejected = plan_proxy_spec(1, 1)
    assert rejected.spec is None
    assert rejected.output_raster is None
    assert rejected.rejection == "proxy_source_raster_invalid"


def test_binding_identity_is_bound_to_revision_and_spec(tmp_path: Path) -> None:
    first = _binding(tmp_path)
    same = _binding(tmp_path)
    other_revision = _binding(tmp_path, revision="rev-b")
    other_spec = _binding(
        tmp_path, spec=ProxySpec(ProxyOutputBounds(960, 540))
    )
    assert first.key == same.key
    assert first.key != other_revision.key
    assert first.key != other_spec.key


def test_unavailable_state_when_no_proxy_was_generated(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    record = owner.record(_binding(tmp_path))
    assert record.state is ProxyState.UNAVAILABLE
    assert record.path is None
    assert owner.resolve(_binding(tmp_path)) is None


def test_failed_generation_keeps_the_original_path_in_use(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = _binding(tmp_path)
    owner.mark_generating(binding)
    assert owner.record(binding).state is ProxyState.GENERATING
    record = owner.mark_failed(binding, "proxy_encode_failed")
    assert record.state is ProxyState.FAILED
    assert record.failure == "proxy_encode_failed"
    assert owner.resolve(binding) is None
    assert binding.original_path.exists()


def test_metadata_of_another_revision_is_stale_never_ready(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = _binding(tmp_path)
    _publish(owner, binding)
    assert owner.record(binding).state is ProxyState.READY
    plan = owner.plan(binding)
    assert plan is not None
    assert owner.resolve(binding) == plan.target_path

    newer = _binding(tmp_path, revision="rev-b")
    newer_plan = owner.plan(newer)
    assert newer_plan is not None
    assert newer_plan.metadata_path != plan.metadata_path
    assert owner.record(newer).state is ProxyState.UNAVAILABLE

    # A reused metadata file whose revision no longer matches is stale.
    plan.metadata_path.write_text(
        plan.metadata_path.read_text(encoding="utf-8").replace(
            '"rev-a"', '"rev-b"'
        ),
        encoding="utf-8",
    )
    assert owner.record(binding).state is ProxyState.STALE
    assert owner.resolve(binding) is None


def test_published_metadata_carries_every_verified_fact(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = _binding(tmp_path)
    metadata = _publish(owner, binding)
    plan = owner.plan(binding)
    assert plan is not None
    document = json.loads(plan.metadata_path.read_text(encoding="utf-8"))
    for key in (
        "original",
        "media_revision",
        "spec",
        "generator_version",
        "facts",
        "original_facts",
        "bytes",
        "frame_count",
        "presentation_start_shift",
        "payload_sha256",
        "metadata_checksum",
    ):
        assert key in document
    facts = document["facts"]
    for key in (
        "presentation_start",
        "duration",
        "frame_rate_mode",
        "declared_frame_rate",
        "frame_count",
        "display_transform",
        "pixel_aspect_ratio",
        "color_primaries",
        "color_transfer",
        "color_matrix",
        "color_range",
        "coded_width",
        "coded_height",
    ):
        assert key in facts
    assert metadata.payload_checksum == sha256_file(plan.target_path)


def test_corrupted_metadata_checksum_is_stale(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = _binding(tmp_path)
    _publish(owner, binding)
    plan = owner.plan(binding)
    assert plan is not None
    document = json.loads(plan.metadata_path.read_text(encoding="utf-8"))
    document["facts"]["duration"] = "9/1"
    plan.metadata_path.write_text(json.dumps(document), encoding="utf-8")
    assert owner.record(binding).state is ProxyState.STALE
    assert owner.resolve(binding) is None


def test_incomplete_metadata_is_stale_never_ready(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = _binding(tmp_path)
    plan = owner.plan(binding)
    assert plan is not None
    plan.target_path.parent.mkdir(parents=True, exist_ok=True)
    plan.target_path.write_bytes(b"proxy-payload")
    plan.metadata_path.write_text(
        json.dumps({"version": 1, "bytes": 13}),
        encoding="utf-8",
    )
    assert owner.record(binding).state is ProxyState.STALE
    assert owner.resolve(binding) is None


def test_truncated_proxy_payload_is_stale_never_wrong_pixels(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = _binding(tmp_path)
    _publish(owner, binding)
    plan = owner.plan(binding)
    assert plan is not None
    plan.target_path.write_bytes(b"x")
    assert owner.record(binding).state is ProxyState.STALE
    assert owner.resolve(binding) is None


def test_mark_ready_requires_published_metadata(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = _binding(tmp_path)
    plan = owner.plan(binding)
    assert plan is not None
    plan.target_path.parent.mkdir(parents=True, exist_ok=True)
    plan.target_path.write_bytes(b"payload")
    with pytest.raises(ValueError):
        owner.mark_ready(binding, plan.target_path)


def test_invalidate_drops_only_that_originals_proxies(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    first = _binding(tmp_path)
    second_original = tmp_path / "second_4k.mp4"
    second_original.write_bytes(b"second")
    second = ProxyBinding(second_original, "rev-a", ProxySpec())
    paths = {}
    for binding in (first, second):
        _publish(owner, binding, payload=b"payload")
        plan = owner.plan(binding)
        assert plan is not None
        owner.record(binding)
        paths[binding.key] = plan
    dropped = owner.invalidate(first.original_path)
    assert [binding.key for binding in dropped] == [first.key]
    assert paths[first.key].target_path.exists() is False
    assert owner.resolve(first) is None
    assert owner.resolve(second) == paths[second.key].target_path


def test_byte_quota_evicts_least_recently_used_proxies(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies", byte_quota=10)
    for index in range(3):
        original = tmp_path / f"clip_{index}.mp4"
        original.write_bytes(b"source")
        binding = ProxyBinding(original, "rev-a", ProxySpec())
        _publish(owner, binding, payload=b"p" * 6)
    snapshot = owner.snapshot()
    assert snapshot.entries == 3
    assert snapshot.byte_quota == 10
    evicted = owner.enforce_quota()
    assert evicted >= 1
    assert owner.snapshot().bytes_used <= owner.byte_quota


def test_record_types_are_typed() -> None:
    with pytest.raises(ValueError):
        ProxyOutputBounds(1281, 720)
    with pytest.raises(ValueError):
        ProxyOutputBounds(1080, 721)
    with pytest.raises(ValueError):
        ProxySpec(gop_frames=PROXY_MAX_GOP_FRAMES + 1)
    binding = ProxyBinding(Path("C:/media/clip.mp4"), "rev-a", ProxySpec())
    with pytest.raises(ValueError):
        ProxyRecord(binding, ProxyState.READY)
    with pytest.raises(ValueError):
        ProxyRecord(binding, ProxyState.FAILED)
    with pytest.raises(ValueError):
        ProxyRecord(binding, ProxyState.READY, Path("x.proxy.mp4"))


def test_proxy_owner_never_imports_project_or_app() -> None:
    import movix.media.proxy as implementation

    source = Path(implementation.__file__).read_text(encoding="utf-8")
    for forbidden in ("from movix.core", "from movix.app", "import movix.core"):
        assert forbidden not in source


def test_proxy_equivalence_accepts_only_provable_proxies() -> None:
    original = _facts(width=3840, height=2160)
    equivalent = _facts(width=1280, height=720)
    report = compare_proxy_facts(original, equivalent)
    assert report.compatible is True
    assert report.mismatches == ()
    assert report.presentation_start_shift == 0

    # Coded raster, bit depth and codec are free to change; frame count may
    # differ by the documented single-frame tail tolerance.
    assert compare_proxy_facts(
        original,
        _facts(width=1280, height=720, frame_count=49),
    ).compatible

    for replacement, reason in (
        (_facts(width=1280, height=720, duration=Fraction(4)), "duration"),
        (
            _facts(
                width=1280,
                height=720,
                display_transform="rotate-90",
            ),
            "display_transform",
        ),
        (
            _facts(width=1280, height=720, pixel_aspect_ratio=Fraction(2)),
            "pixel_aspect_ratio",
        ),
        (_facts(width=1280, height=720, frame_count=45), "frame_count"),
        (
            _facts(width=1280, height=720, cadence_complete=False),
            "presentation_pts_not_monotonic",
        ),
        (
            _facts(width=1280, height=720, frame_rate_mode="unknown"),
            "proxy_cadence_unknown",
        ),
        (
            _facts(width=1280, height=720, color=("bt709", None, None, None)),
            "color_primaries",
        ),
    ):
        report = compare_proxy_facts(original, replacement)
        assert report.compatible is False
        assert reason in report.mismatches


def test_proxy_presentation_start_may_be_rebased_to_the_origin() -> None:
    original = _facts(start=Fraction(1), duration=Fraction(2))
    rebased = _facts(start=Fraction(0), duration=Fraction(2))
    report = compare_proxy_facts(original, rebased)
    assert report.compatible is True
    assert report.presentation_start_shift == Fraction(-1)
    shifted = _facts(start=Fraction(2), duration=Fraction(2))
    assert compare_proxy_facts(original, shifted).compatible is False


@pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
def test_generate_proxy_media_publishes_a_revision_bound_proxy(
    tmp_path: Path,
) -> None:
    import av

    source = FIXTURES / "preview_25fps.mp4"
    binding = ProxyBinding(
        source,
        "rev-a",
        ProxySpec(gop_frames=PROXY_MAX_GOP_FRAMES),
    )
    owner = ProxyMediaOwner(tmp_path / "proxies")
    plan = owner.plan(binding)
    assert plan is not None
    owner.mark_generating(binding)
    target = generate_proxy_media(plan)
    record = owner.mark_ready(binding, target)
    assert record.state is ProxyState.READY
    assert owner.resolve(binding) == target
    assert record.metadata is not None
    metadata = record.metadata
    assert metadata.media_revision == "rev-a"
    assert metadata.spec == binding.spec
    assert metadata.generator_version == PROXY_GENERATOR_VERSION
    assert metadata.facts.coded_height == 96  # smaller than the 720p target
    assert metadata.facts.frame_count == 50
    assert metadata.facts.duration == Fraction(2)
    assert metadata.facts.pts_monotonic
    assert metadata.facts.color_range == metadata.original_facts.color_range
    assert record.proxy_revision == metadata.proxy_revision

    # The encoded proxy is a real, decodable, editing-friendly file.
    container = av.open(str(target))
    try:
        stream = container.streams.video[0]
        assert stream.codec_context.name in ("h264", "libx264")
        keyframe_gaps: list[int] = []
        index = 0
        last_keyframe = None
        for packet in container.demux(stream):
            if packet.is_keyframe:
                if last_keyframe is not None:
                    keyframe_gaps.append(index - last_keyframe)
                last_keyframe = index
            index += 1
        assert index > 0
        assert all(gap <= PROXY_MAX_GOP_FRAMES for gap in keyframe_gaps)
    finally:
        container.close()
    assert record.byte_size > 0


@pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
def test_proxy_preserves_full_range_and_variable_timestamps(
    tmp_path: Path,
) -> None:
    import av

    source = tmp_path / "full-range.mp4"
    time_base = Fraction(1, 1_000_000)
    timestamps = (0, 4_167, 8_333, 33_333, 50_000, 66_667)
    with av.open(str(source), mode="w") as container:
        stream = container.add_stream("libx264", rate=60)
        stream.width = 160
        stream.height = 96
        stream.pix_fmt = "yuv420p"
        stream.time_base = time_base
        stream.codec_context.time_base = time_base
        stream.codec_context.color_range = 2
        for timestamp in timestamps:
            frame = av.VideoFrame(160, 96, "yuv420p")
            frame.pts = timestamp
            frame.time_base = time_base
            frame.color_range = 2
            for plane, value in zip(frame.planes, (218, 128, 128)):
                plane.update(bytes([value]) * plane.buffer_size)
            container.mux(stream.encode(frame))
        container.mux(stream.encode(None))

    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = ProxyBinding(source, "rev-a", ProxySpec())
    plan = owner.plan(binding)
    assert plan is not None
    target = generate_proxy_media(plan)
    with av.open(str(target)) as container:
        frames = list(container.decode(video=0))
    assert [frame.pts * frame.time_base for frame in frames] == [
        timestamp * time_base for timestamp in timestamps
    ]
    assert all(frame.color_range == 2 for frame in frames)
    assert all(abs(bytes(frame.planes[0])[0] - 218) <= 3 for frame in frames)


@pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
def test_cancelled_proxy_generation_keeps_the_original_and_state_failed(
    tmp_path: Path,
) -> None:
    from threading import Event

    source = FIXTURES / "preview_25fps.mp4"
    binding = ProxyBinding(source, "rev-a", ProxySpec())
    owner = ProxyMediaOwner(tmp_path / "proxies")
    plan = owner.plan(binding)
    assert plan is not None
    cancel_event = Event()
    cancel_event.set()
    with pytest.raises(ProxyGenerationError) as failure:
        generate_proxy_media(plan, cancel_event=cancel_event)
    assert failure.value.code == PROXY_GENERATION_CANCELLED
    owner.mark_failed(binding, failure.value.code)
    assert owner.resolve(binding) is None
    assert plan.target_path.exists() is False
    assert plan.metadata_path.exists() is False
    assert binding.original_path.exists() is True


@pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
def test_incompatible_original_facts_publish_nothing(tmp_path: Path) -> None:
    source = FIXTURES / "preview_25fps.mp4"
    binding = ProxyBinding(source, "rev-a", ProxySpec())
    owner = ProxyMediaOwner(tmp_path / "proxies")
    plan = owner.plan(binding)
    assert plan is not None
    incompatible = _facts(display_transform="rotate-90")
    with pytest.raises(ProxyGenerationError) as failure:
        generate_proxy_media(plan, original_facts=incompatible)
    assert failure.value.code == PROXY_GENERATION_NOT_EQUIVALENT
    assert plan.target_path.exists() is False
    assert plan.metadata_path.exists() is False
    assert owner.record(binding).state is ProxyState.UNAVAILABLE

def test_binding_key_is_derived_once_per_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A per-frame consumer must not re-resolve the path on every read."""

    from movix.media import proxy as proxy_module

    calls = []
    original = proxy_module._normalized_path

    def counted(path: Path) -> str:
        calls.append(path)
        return original(path)

    monkeypatch.setattr(proxy_module, "_normalized_path", counted)
    binding = _binding(tmp_path)
    constructed = len(calls)
    for _ in range(5):
        assert binding.key
    assert len(calls) == constructed
    assert binding.key == _binding(tmp_path).key


def test_a_ready_record_is_revalidated_by_file_identity_not_reparsed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unchanged READY proxy answers from the verified record.

    Program Preview asks for the same binding once per displayed frame.  The
    metadata document may only be read and parsed again when the derived files
    actually changed, and any such change must still force the full validation.
    """

    from movix.media import proxy as proxy_module

    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = _binding(tmp_path)
    _publish(owner, binding)
    assert owner.record(binding).state is ProxyState.READY

    reads = []
    original_open = Path.open

    def counted_open(self, *args, **kwargs):
        if self.name.endswith(".proxy.json") and args[:1] == ("rb",):
            reads.append(self)
        return original_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", counted_open)
    for _ in range(5):
        assert owner.record(binding).state is ProxyState.READY
    assert reads == []

    # A replaced metadata document is a different file identity, so the record
    # is read and validated again instead of being trusted.
    plan = owner.plan(binding)
    assert plan is not None
    plan.metadata_path.write_text(
        plan.metadata_path.read_text(encoding="utf-8").replace(
            '"rev-a"', '"rev-b"'
        ),
        encoding="utf-8",
    )
    assert owner.record(binding).state is ProxyState.STALE
    assert len(reads) >= 1
    assert owner.resolve(binding) is None


def test_a_truncated_ready_payload_is_still_stale(
    tmp_path: Path,
) -> None:
    """The cached READY record never hides a payload replaced on disk."""

    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = _binding(tmp_path)
    _publish(owner, binding)
    assert owner.record(binding).state is ProxyState.READY
    plan = owner.plan(binding)
    assert plan is not None
    plan.target_path.write_bytes(b"proxy-payload-truncated")
    assert owner.record(binding).state is ProxyState.STALE
    assert owner.resolve(binding) is None


def test_proxy_revision_is_derived_once_per_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The verified identity of a proxy is not recomputed per demand."""

    from movix.media import proxy as proxy_module

    owner = ProxyMediaOwner(tmp_path / "proxies")
    binding = _binding(tmp_path)
    metadata = _publish(owner, binding)
    calls = []
    original = proxy_module._normalized_path

    def counted(path: Path) -> str:
        calls.append(path)
        return original(path)

    monkeypatch.setattr(proxy_module, "_normalized_path", counted)
    revision = metadata.proxy_revision
    derived = len(calls)
    for _ in range(5):
        assert metadata.proxy_revision == revision
    assert len(calls) == derived
