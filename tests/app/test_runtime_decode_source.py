"""RuntimeDecodeSourceResolver: original/proxy decision and its typed reasons.

The resolver is the single runtime owner of "decode from original or proxy".
These cases pin the accept rules (revision, metadata, checksum, verified facts,
range, generator) and the fact that every failure returns the original with a
typed reason instead of a usable-looking proxy.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    DecodeFallbackReason,
    DecodeSourceDecision,
    DecodeSourceKind,
    DecodeStreamRequest,
    RuntimeDecodeSourceResolver,
    TimelineFilmstripDecodeSourceAdapter,
)
from movix.app.runtime_decode_source import media_revision_identity
from movix.core import ContainerStreamBinding, FrameRate, StreamKind, Time
from movix.media import (
    PROXY_GENERATOR_VERSION,
    ProxyBinding,
    ProxyMediaFacts,
    ProxyMediaOwner,
    ProxySpec,
    publish_proxy_metadata,
)
from movix.media.proxy_policy import ProxyMode

FOUR_K = (3840, 2160)
HD = (1920, 1080)


def _facts(
    *,
    width: int = 1280,
    height: int = 720,
    duration: Fraction = Fraction(10),
    frame_count: int = 250,
    display_transform: str = "rotate-0",
    pixel_aspect_ratio: Fraction = Fraction(1),
    color: tuple[str | None, ...] = ("bt709", "bt709", "bt709", "limited"),
    container_stream_index: int = 0,
) -> ProxyMediaFacts:
    return ProxyMediaFacts(
        presentation_start=Fraction(0),
        duration=duration,
        frame_rate_mode="constant",
        declared_frame_rate=Fraction(25),
        frame_count=frame_count,
        display_transform=display_transform,
        pixel_aspect_ratio=pixel_aspect_ratio,
        color_primaries=color[0],
        color_transfer=color[1],
        color_matrix=color[2],
        color_range=color[3],
        coded_width=width,
        coded_height=height,
        cadence_complete=True,
        container_stream_index=container_stream_index,
    )


def _request(
    original: Path,
    *,
    revision: str = "rev-a",
    raster: tuple[int, int] = FOUR_K,
    required: tuple[Fraction, Fraction] | None = None,
    artifact_facts: ProxyMediaFacts | None = None,
) -> DecodeStreamRequest:
    return DecodeStreamRequest(
        asset_id="asset-1",
        original_path=original,
        media_revision=revision,
        container_stream_index=0,
        format_stream_id=None,
        coded_width=raster[0],
        coded_height=raster[1],
        pixel_aspect_ratio=Fraction(1),
        color_primaries="bt709",
        color_transfer="bt709",
        color_matrix="bt709",
        color_range="limited",
        required_start=None if required is None else required[0],
        required_duration=None if required is None else required[1],
        original_facts=artifact_facts,
    )


def _publish(
    owner: ProxyMediaOwner,
    original: Path,
    *,
    revision: str = "rev-a",
    facts: ProxyMediaFacts | None = None,
    original_facts: ProxyMediaFacts | None = None,
    payload: bytes = b"proxy-bytes",
) -> ProxyBinding:
    binding = ProxyBinding(original, revision, ProxySpec())
    plan = owner.plan(binding)
    assert plan is not None
    plan.target_path.parent.mkdir(parents=True, exist_ok=True)
    plan.target_path.write_bytes(payload)
    publish_proxy_metadata(
        plan,
        facts=facts or _facts(width=1280, height=720),
        original_facts=original_facts or _facts(width=3840, height=2160),
    )
    return binding


def _original(tmp_path: Path, name: str = "original_4k.mp4") -> Path:
    path = tmp_path / name
    path.write_bytes(b"original-4k-bytes")
    return path


def test_no_proxy_artefact_means_the_original_is_used(tmp_path: Path) -> None:
    """The resolver never gates by raster; it reports the typed proxy state.

    Whether a source is *worth* a proxy is the session policy's decision. The
    resolver only answers "which file", and a small source without an artefact
    simply stays on its original media with the exact reason.
    """

    resolver = RuntimeDecodeSourceResolver(ProxyMediaOwner(tmp_path / "p"))
    binding = resolver.bind(_request(_original(tmp_path), raster=HD))
    assert binding.source_kind is DecodeSourceKind.ORIGINAL
    assert binding.decision is DecodeSourceDecision.ORIGINAL_FALLBACK
    assert binding.fallback_reason is DecodeFallbackReason.PROXY_UNAVAILABLE
    assert binding.path.name == "original_4k.mp4"


def test_missing_proxy_falls_back_to_the_original(tmp_path: Path) -> None:
    resolver = RuntimeDecodeSourceResolver(ProxyMediaOwner(tmp_path / "p"))
    binding = resolver.bind(_request(_original(tmp_path)))
    assert binding.source_kind is DecodeSourceKind.ORIGINAL
    assert binding.decision is DecodeSourceDecision.ORIGINAL_FALLBACK
    assert binding.fallback_reason is DecodeFallbackReason.PROXY_UNAVAILABLE
    assert binding.proxy_state is not None
    assert binding.proxy_state.value == "unavailable"


def test_verified_proxy_becomes_the_decode_source(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    written = _publish(owner, original)
    resolver = RuntimeDecodeSourceResolver(owner)
    binding = resolver.bind(_request(original))
    assert binding.source_kind is DecodeSourceKind.PROXY
    assert binding.decision is DecodeSourceDecision.PROXY
    assert binding.fallback_reason is None
    assert binding.path != original
    assert binding.path.exists()
    assert binding.proxy_binding_key == written.key
    assert binding.proxy_revision is not None
    assert binding.generator_version == PROXY_GENERATOR_VERSION
    assert binding.coded_raster == (1280, 720)
    assert binding.proxy_raster == (1280, 720)
    assert binding.original_media_revision == "rev-a"
    assert binding.decode_source_identity.startswith("proxy:")
    assert resolver.diagnostics()["proxy_uses"] == 1


def test_proxy_identity_differs_from_the_original_identity(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    _publish(owner, original)
    resolver = RuntimeDecodeSourceResolver(owner)
    proxy = resolver.bind(_request(original))
    original_binding = RuntimeDecodeSourceResolver(
        ProxyMediaOwner(tmp_path / "empty")
    ).bind(_request(original))
    assert proxy.decode_source_identity != original_binding.decode_source_identity
    assert proxy.original_media_revision == original_binding.original_media_revision


def test_failed_generation_is_a_typed_fallback(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    binding = ProxyBinding(original, "rev-a", ProxySpec())
    owner.mark_failed(binding, "proxy_generation_encode_failed")
    resolver = RuntimeDecodeSourceResolver(owner)
    result = resolver.bind(_request(original))
    assert result.decision is DecodeSourceDecision.ORIGINAL_FALLBACK
    assert result.fallback_reason is DecodeFallbackReason.PROXY_FAILED
    assert result.path == original


def test_generating_proxy_is_a_typed_fallback(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    owner.mark_generating(ProxyBinding(original, "rev-a", ProxySpec()))
    resolver = RuntimeDecodeSourceResolver(owner)
    result = resolver.bind(_request(original))
    assert result.fallback_reason is DecodeFallbackReason.PROXY_GENERATING
    assert result.proxy_state is not None and result.proxy_state.value == "generating"


def test_payload_checksum_mismatch_is_never_used(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    binding = _publish(owner, original)
    plan = owner.plan(binding)
    assert plan is not None
    plan.target_path.write_bytes(b"proxy-bytez")
    resolver = RuntimeDecodeSourceResolver(owner)
    result = resolver.bind(_request(original))
    assert result.decision is DecodeSourceDecision.ORIGINAL_FALLBACK
    assert result.fallback_reason is DecodeFallbackReason.PROXY_CHECKSUM_MISMATCH
    assert resolver.diagnostics()["checksum_rejections"] == 1


def test_incompatible_facts_fall_back_to_the_original(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    _publish(
        owner,
        original,
        facts=_facts(width=1280, height=720, display_transform="rotate-90"),
    )
    resolver = RuntimeDecodeSourceResolver(owner)
    result = resolver.bind(_request(original))
    assert result.fallback_reason is (
        DecodeFallbackReason.PROXY_FACTS_INCOMPATIBLE
    )
    assert resolver.diagnostics()["fact_rejections"] == 1


def test_fresh_original_facts_override_the_recorded_ones(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    _publish(owner, original)
    resolver = RuntimeDecodeSourceResolver(owner)
    changed = _facts(
        width=3840,
        height=2160,
        pixel_aspect_ratio=Fraction(2),
    )
    result = resolver.bind(
        _request(original, artifact_facts=changed)
    )
    assert result.fallback_reason is (
        DecodeFallbackReason.PROXY_FACTS_INCOMPATIBLE
    )


def test_unsupported_generator_version_is_not_used(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    _publish(owner, original)
    resolver = RuntimeDecodeSourceResolver(
        owner,
        supported_generator_version=PROXY_GENERATOR_VERSION + 1,
    )
    result = resolver.bind(_request(original))
    assert result.fallback_reason is DecodeFallbackReason.PROXY_SPEC_UNSUPPORTED


def test_proxy_must_cover_the_required_source_range(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    _publish(
        owner,
        original,
        facts=_facts(duration=Fraction(4)),
        original_facts=_facts(
            width=3840,
            height=2160,
            duration=Fraction(4),
        ),
    )
    resolver = RuntimeDecodeSourceResolver(owner)
    inside = resolver.bind(
        _request(original, required=(Fraction(1), Fraction(2)))
    )
    assert inside.source_kind is DecodeSourceKind.PROXY
    outside = resolver.bind(
        _request(original, required=(Fraction(3), Fraction(5)))
    )
    assert outside.fallback_reason is (
        DecodeFallbackReason.PROXY_RANGE_INSUFFICIENT
    )


def test_revision_change_invalidates_the_proxy_immediately(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    _publish(owner, original)
    resolver = RuntimeDecodeSourceResolver(owner)
    first = resolver.bind(_request(original))
    assert first.source_kind is DecodeSourceKind.PROXY
    epoch = resolver.epoch
    second = resolver.bind(_request(original, revision="rev-b"))
    assert second.source_kind is DecodeSourceKind.ORIGINAL
    assert second.path == original
    assert resolver.epoch > epoch
    assert resolver.diagnostics()["revision_invalidations"] == 1
    # The old proxy of the previous revision was dropped with it.
    assert owner.record(ProxyBinding(original, "rev-a", ProxySpec())).path is None


def test_epoch_changes_only_when_the_decision_changes(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    _publish(owner, original)
    resolver = RuntimeDecodeSourceResolver(owner)
    resolver.bind(_request(original))
    epoch = resolver.epoch
    resolver.bind(_request(original))
    assert resolver.epoch == epoch
    owner.invalidate(original)
    resolver.bind(_request(original))
    assert resolver.epoch > epoch


def test_resolver_has_no_project_or_qt_dependency() -> None:
    import movix.app.runtime_decode_source as implementation

    source = Path(implementation.__file__).read_text(encoding="utf-8")
    for forbidden in ("PySide6", "movix.ui", "movix.export"):
        assert forbidden not in source


@pytest.mark.parametrize(
    "reason",
    [
        DecodeFallbackReason.PROXY_UNAVAILABLE,
        DecodeFallbackReason.PROXY_GENERATING,
        DecodeFallbackReason.PROXY_FAILED,
        DecodeFallbackReason.PROXY_STALE,
        DecodeFallbackReason.PROXY_SPEC_UNSUPPORTED,
        DecodeFallbackReason.PROXY_RANGE_INSUFFICIENT,
    ],
)
def test_every_fallback_keeps_the_original_path(
    tmp_path: Path,
    reason: DecodeFallbackReason,
) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    resolver = RuntimeDecodeSourceResolver(owner)
    request = _request(original)
    if reason is DecodeFallbackReason.PROXY_GENERATING:
        owner.mark_generating(ProxyBinding(original, "rev-a", ProxySpec()))
    elif reason is DecodeFallbackReason.PROXY_FAILED:
        owner.mark_failed(
            ProxyBinding(original, "rev-a", ProxySpec()),
            "proxy_generation_encode_failed",
        )
    result = resolver.bind(request)
    assert result.path == original
    assert result.source_kind is DecodeSourceKind.ORIGINAL



def _filmstrip_stream_facts(*, width: int = 3840, height: int = 2160):
    from movix.media import TimelineFilmstripStreamFacts

    return TimelineFilmstripStreamFacts(
        container_stream_index=0,
        format_stream_id=None,
        coded_width_pixels=width,
        coded_height_pixels=height,
        pixel_aspect_ratio=Fraction(1),
        presentation_start=Time.zero(),
        duration=Time.seconds(Fraction(10)),
        frame_rate_mode="constant",
        declared_frame_rate=Fraction(25),
        color_primaries="bt709",
        color_transfer="bt709",
        color_matrix="bt709",
        color_range="limited",
    )


def _filmstrip_identity(*, width: int = 3840, height: int = 2160):
    """A filmstrip sample identity carrying real observed stream facts."""

    from movix.media import (
        CadenceProbeMode,
        MediaLocationObservation,
        MediaUriKind,
        TimelineFilmstripSampleIdentity,
        observe_media_target,
    )
    from tests.core.support import local_media_target

    media_root = Path(__file__).parents[1] / "fixtures" / "media"
    source = (media_root / "av_sync_preview.mp4").resolve()
    target = local_media_target(str(source))
    observation = observe_media_target(
        "asset-1",
        target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    signature = observation.revision_signature.physical_streams[0]
    binding = ContainerStreamBinding(
        signature.container_stream_index,
        StreamKind.VIDEO,
        signature.format_stream_id,
    )
    return TimelineFilmstripSampleIdentity(
        asset_id="asset-1",
        stream_id="video-stream-0",
        target=target,
        binding=binding,
        media_revision=1,
        revision_signature=observation.revision_signature,
        source_presentation_time=Time.seconds(Fraction(1)),
        presentation_offset=Time.zero(),
        display_transform=signature.display_transform,
        display_width_pixels=96,
        display_height_pixels=54,
        implementation_revision=1,
        stream_facts=_filmstrip_stream_facts(width=width, height=height),
    )


def test_filmstrip_adapter_prefers_the_verified_proxy(tmp_path: Path) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    identity = _filmstrip_identity()
    revision = media_revision_identity(identity.revision_signature)
    published = _publish(owner, original, revision=revision)
    adapter = TimelineFilmstripDecodeSourceAdapter(
        RuntimeDecodeSourceResolver(owner)
    )
    binding = adapter.resolve_filmstrip_decode_source(
        identity,
        original_path=original,
        latest_source_time=Time.seconds(Fraction(4)),
    )
    assert binding is not None
    assert binding.is_proxy
    assert binding.fallback_reason is None
    assert binding.decode_file is not None
    assert binding.decode_file.path != original
    assert binding.decode_file.path.exists()
    assert binding.decode_file.byte_size == len(b"proxy-bytes")
    assert binding.decode_file.coded_width_pixels == 1280
    assert binding.decode_file.coded_height_pixels == 720
    assert binding.decode_file.first_presentation_time == Time.zero()
    assert binding.decode_file.duration == Time.seconds(Fraction(10))
    assert binding.decode_file.frame_rate == FrameRate(25, 1)
    assert binding.raster_scale == Fraction(1, 3)
    assert binding.proxy_spec == published.spec
    assert binding.proxy_spec.identity == published.spec.identity
    assert binding.generator_version == PROXY_GENERATOR_VERSION
    assert binding.stream_binding == identity.binding
    assert binding.proxy_revision is not None
    assert binding.original_media_revision == revision
    assert binding.source_identity.startswith("proxy:")
    assert binding.derived_width_pixels == 96
    assert binding.derived_height_pixels == 54


def test_filmstrip_adapter_reports_a_typed_original_fallback(
    tmp_path: Path,
) -> None:
    identity = _filmstrip_identity()
    original = _original(tmp_path)
    owner = ProxyMediaOwner(tmp_path / "proxies")
    owner.mark_generating(
        ProxyBinding(
            original,
            media_revision_identity(identity.revision_signature),
            ProxySpec(),
        )
    )
    adapter = TimelineFilmstripDecodeSourceAdapter(
        RuntimeDecodeSourceResolver(owner)
    )
    binding = adapter.resolve_filmstrip_decode_source(
        identity,
        original_path=original,
        latest_source_time=Time.seconds(Fraction(2)),
    )
    assert binding is not None
    assert not binding.is_proxy
    assert binding.decode_file is None
    assert binding.raster_scale == Fraction(1)
    assert binding.stream_binding == identity.binding
    assert binding.fallback_reason == DecodeFallbackReason.PROXY_GENERATING.value


def test_filmstrip_adapter_never_binds_incompatible_facts(
    tmp_path: Path,
) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    identity = _filmstrip_identity()
    revision = media_revision_identity(identity.revision_signature)
    _publish(
        owner,
        original,
        revision=revision,
        facts=_facts(
            width=1280,
            height=720,
            color=("bt470bg", "bt709", "bt709", "limited"),
        ),
    )
    adapter = TimelineFilmstripDecodeSourceAdapter(
        RuntimeDecodeSourceResolver(owner)
    )
    binding = adapter.resolve_filmstrip_decode_source(
        identity,
        original_path=original,
        latest_source_time=Time.seconds(Fraction(2)),
    )
    assert binding is not None
    assert not binding.is_proxy
    assert (
        binding.fallback_reason
        == DecodeFallbackReason.PROXY_FACTS_INCOMPATIBLE.value
    )


def test_filmstrip_adapter_drops_the_proxy_when_the_revision_changes(
    tmp_path: Path,
) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    identity = _filmstrip_identity()
    revision = media_revision_identity(identity.revision_signature)
    published = _publish(owner, original, revision=revision)
    adapter = TimelineFilmstripDecodeSourceAdapter(
        RuntimeDecodeSourceResolver(owner)
    )
    first = adapter.resolve_filmstrip_decode_source(
        identity,
        original_path=original,
        latest_source_time=Time.seconds(Fraction(2)),
    )
    assert first is not None and first.is_proxy
    # A re-observed original with a different revision identity (a changed
    # file) must never keep decoding the previous file's proxy.
    changed = _identity_with_revision(identity, revision + "-changed")
    second = adapter.resolve_filmstrip_decode_source(
        changed,
        original_path=original,
        latest_source_time=Time.seconds(Fraction(2)),
    )
    assert second is not None
    assert not second.is_proxy
    assert second.fallback_reason is not None
    assert second.fallback_reason != first.fallback_reason
    assert owner.plan(published).target_path.exists() is False


def test_filmstrip_adapter_requires_observed_stream_facts() -> None:
    identity = _filmstrip_identity()
    bare = _without_stream_facts(identity)
    adapter = TimelineFilmstripDecodeSourceAdapter(
        RuntimeDecodeSourceResolver(ProxyMediaOwner(None))
    )
    assert (
        adapter.resolve_filmstrip_decode_source(
            bare,
            original_path=Path("original.mp4"),
            latest_source_time=Time.zero(),
        )
        is None
    )


def test_filmstrip_adapter_covers_the_requested_source_time(
    tmp_path: Path,
) -> None:
    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    identity = _filmstrip_identity()
    revision = media_revision_identity(identity.revision_signature)
    _publish(owner, original, revision=revision)
    adapter = TimelineFilmstripDecodeSourceAdapter(
        RuntimeDecodeSourceResolver(owner)
    )
    covered = adapter.resolve_filmstrip_decode_source(
        identity,
        original_path=original,
        latest_source_time=Time.seconds(Fraction(9)),
    )
    assert covered is not None and covered.is_proxy
    uncovered = adapter.resolve_filmstrip_decode_source(
        identity,
        original_path=original,
        latest_source_time=Time.seconds(Fraction(30)),
    )
    assert uncovered is not None
    assert not uncovered.is_proxy
    assert (
        uncovered.fallback_reason
        == DecodeFallbackReason.PROXY_RANGE_INSUFFICIENT.value
    )


def test_proxy_decode_failed_reason_matches_the_media_vocabulary() -> None:
    from movix.media import FILMSTRIP_PROXY_DECODE_FAILED_REASON

    assert (
        DecodeFallbackReason.PROXY_DECODE_FAILED.value
        == FILMSTRIP_PROXY_DECODE_FAILED_REASON
    )


def _without_stream_facts(identity):
    from dataclasses import replace

    return replace(identity, stream_facts=None)


def _identity_with_revision(identity, revision: str):
    """A second observation whose revision identity differs (changed file)."""

    from dataclasses import replace

    baseline = identity.revision_signature
    changed = type(baseline)(
        signature_kind=baseline.signature_kind,
        file_identity=baseline.file_identity,
        size_bytes=baseline.size_bytes + 1,
        modified_time_ns=baseline.modified_time_ns + 1,
        physical_streams=baseline.physical_streams,
    )
    return replace(
        identity,
        media_revision=identity.media_revision + 1,
        revision_signature=changed,
    )

def test_repeated_demands_reuse_one_binding_and_one_path_normalization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A steady Program demand must not re-derive its own identity.

    Program Preview binds the same video stream once per displayed frame.  The
    binding of one (path, revision, spec) and the normalized form of one path
    spelling are pure derivations, so they are memoized; the verification
    itself (stat, checksum identity, facts, range) still runs on every demand.
    """

    from movix.app import runtime_decode_source as module

    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    _publish(owner, original)
    resolver = RuntimeDecodeSourceResolver(owner)
    request = _request(original)
    resolver.bind(request)

    normalizations = []
    original_normalized = module._normalized

    def counted(path: Path) -> str:
        normalizations.append(path)
        return original_normalized(path)

    monkeypatch.setattr(module, "_normalized", counted)
    bindings = []
    for _ in range(5):
        binding = resolver.bind(request)
        assert binding.source_kind is DecodeSourceKind.PROXY
        bindings.append(binding)

    # No path re-resolution and no new binding construction per demand.
    assert normalizations == []
    assert len({id(binding) for binding in bindings}) == 5
    assert len(resolver._bindings) == 1

    # A changed revision is another identity: it gets its own binding (and is
    # verified again) instead of reusing the previous one. The path spelling
    # itself is unchanged, so its normalization stays memoized.
    newer = _request(original, revision="rev-b")
    assert resolver.bind(newer).source_kind is DecodeSourceKind.ORIGINAL
    assert len(resolver._bindings) == 2
    assert normalizations == []


def test_a_new_revision_never_reuses_the_previous_proxy_binding(
    tmp_path: Path,
) -> None:
    """Reuse is per identity; a proxy is never answered for another revision."""

    owner = ProxyMediaOwner(tmp_path / "proxies")
    original = _original(tmp_path)
    binding = _publish(owner, original)
    resolver = RuntimeDecodeSourceResolver(owner)
    first = resolver.bind(_request(original))
    assert first.source_kind is DecodeSourceKind.PROXY
    plan = owner.plan(binding)
    assert plan is not None and plan.target_path.exists()

    # A changed revision is another verified identity: the previous proxy is
    # invalidated (its derived files are dropped) and is never reused,
    # relabelled or silently answered for the new revision.
    changed = resolver.bind(_request(original, revision="rev-b"))
    assert changed.source_kind is DecodeSourceKind.ORIGINAL
    assert changed.decode_source_identity.startswith("original:")
    assert not plan.target_path.exists()
    assert owner.record(binding).state.value == "unavailable"
