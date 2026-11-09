"""Runtime resolution of the decode source for Preview and Timeline.

Owner: ``movix.app``. This is the single runtime authority that decides whether
one Asset's *video stream* is decoded from its original media or from a verified
proxy, and it produces a typed binding instead of a bare path.

The resolver is a reader. It never writes the Project, history, dirty, revision,
recovery, Export or any saved document; a decision is per-demand runtime state
that can change (and change back) without any工程 consequence:

* the original Asset, its media revision and its stream binding stay the only
  engineering identity of the media;
* a proxy may only become the decode source when its metadata is complete, its
  payload checksum matches, its own probe succeeded, its verified facts are
  compatible with the original and its generator/spec is still supported;
* everything else (unavailable, generating, failed, stale, checksum mismatch,
  fact incompatibility, unsupported spec, insufficient time range) returns the
  original with a typed fallback reason. Preview never waits for a proxy and no
  failure is disguised as a ready proxy;
* a changed original media revision invalidates its proxies immediately, so a
  later demand can never keep decoding the previous file's proxy.

Export never calls this resolver: it always reads the original media.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
import hashlib
from pathlib import Path
from threading import RLock

from movix.core import FrameRate, Time
from movix.media import (
    FILMSTRIP_DECODE_SOURCE_PROXY,
    SampleDecodeFile,
    TimelineFilmstripDecodeBinding,
    TimelineFilmstripDecodeSourceKind,
    TimelineFilmstripSampleIdentity,
    TimelineFilmstripStreamFacts,
)
from movix.media.proxy import (
    PROXY_GENERATOR_VERSION,
    ProxyBinding,
    ProxyMediaFacts,
    ProxyMediaOwner,
    ProxyMetadata,
    ProxyRecord,
    ProxySpec,
    ProxyState,
    compare_proxy_facts,
    plan_proxy_spec,
    proxy_spec_plan_for_facts,
    sha256_file,
)
from movix.media.proxy_policy import ProxyMode

PROXY_DECODE_SOURCE_KIND = "proxy"
ORIGINAL_DECODE_SOURCE_KIND = "original"

MAX_CACHED_SOURCE_VERIFICATIONS = 64
"""Byte/entry bound of the per-process proxy verification memo."""

MAX_CACHED_BINDINGS = 64
"""Entry bound of the memoized proxy bindings of one resolver."""

MAX_CACHED_NORMALIZED_PATHS = 256
"""Entry bound of the memoized path normalizations of one resolver."""


class DecodeSourceKind(str, Enum):
    """Which physical file a demand is decoded from."""

    ORIGINAL = ORIGINAL_DECODE_SOURCE_KIND
    PROXY = PROXY_DECODE_SOURCE_KIND


class DecodeSourceDecision(str, Enum):
    """Why the resolver returned the binding it returned."""

    PROXY = "proxy"
    ORIGINAL = "original"
    ORIGINAL_FALLBACK = "original_fallback"


class DecodeFallbackReason(str, Enum):
    """Typed reason a proxy was not used (always paired with ORIGINAL)."""

    NOT_PROXIED = "not_proxied"
    PROXY_UNAVAILABLE = "proxy_unavailable"
    PROXY_GENERATING = "proxy_generating"
    PROXY_FAILED = "proxy_failed"
    PROXY_STALE = "proxy_stale"
    PROXY_METADATA_INVALID = "proxy_metadata_invalid"
    PROXY_CHECKSUM_MISMATCH = "proxy_checksum_mismatch"
    PROXY_FACTS_INCOMPATIBLE = "proxy_facts_incompatible"
    PROXY_SPEC_UNSUPPORTED = "proxy_spec_unsupported"
    PROXY_RANGE_INSUFFICIENT = "proxy_range_insufficient"
    PROXY_NO_DIRECTORY = "proxy_no_directory"
    PROXY_DECODE_FAILED = "proxy_decode_failed"
    PROXY_DISABLED = "proxy_disabled"


@dataclass(frozen=True, slots=True)
class DecodeStreamRequest:
    """Everything the resolver needs to bind one video stream.

    Every field is either a Project fact (asset id, stream binding) or a fresh
    media observation (revision identity, raster, colour). Nothing here is
    persisted by this module.
    """

    asset_id: str
    original_path: Path
    media_revision: str
    container_stream_index: int
    format_stream_id: int | None
    coded_width: int
    coded_height: int
    pixel_aspect_ratio: Fraction
    display_rotation_degrees_cw: int = 0
    mirrored_horizontally: bool = False
    color_primaries: str | None = None
    color_transfer: str | None = None
    color_matrix: str | None = None
    color_range: str | None = None
    required_start: Fraction | None = None
    required_duration: Fraction | None = None
    proxy_mode: ProxyMode = ProxyMode.AUTO
    original_facts: ProxyMediaFacts | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        object.__setattr__(self, "original_path", Path(self.original_path))
        if not isinstance(self.media_revision, str) or not self.media_revision:
            raise ValueError("media_revision must be a non-empty string")
        for name in ("container_stream_index", "coded_width", "coded_height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
        if self.container_stream_index < 0:
            raise ValueError("container_stream_index must be non-negative")
        if self.coded_width < 1 or self.coded_height < 1:
            raise ValueError("the coded raster must be positive")
        if (
            not isinstance(self.pixel_aspect_ratio, Fraction)
            or self.pixel_aspect_ratio <= 0
        ):
            raise ValueError("pixel_aspect_ratio must be a positive Fraction")
        if self.display_rotation_degrees_cw not in (0, 90, 180, 270):
            raise ValueError("display rotation must be 0, 90, 180 or 270")
        for name in ("required_start", "required_duration"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, Fraction):
                raise TypeError(f"{name} must be a Fraction or None")
        if self.required_start is not None and self.required_start < 0:
            raise ValueError("required_start must be non-negative")
        if not isinstance(self.proxy_mode, ProxyMode):
            raise TypeError("proxy_mode must be a ProxyMode")

    def proxy_spec_plan(self):
        """The exact proxy raster plan of this stream (raster rule only)."""

        if self.original_facts is not None:
            return proxy_spec_plan_for_facts(self.original_facts)
        return plan_proxy_spec(
            self.coded_width,
            self.coded_height,
            rotation_degrees_cw=self.display_rotation_degrees_cw,
            pixel_aspect_ratio=self.pixel_aspect_ratio,
        )

    @property
    def display_transform(self) -> str:
        suffix = "-mirror" if self.mirrored_horizontally else ""
        return f"rotate-{self.display_rotation_degrees_cw}{suffix}"

    @property
    def required_end(self) -> Fraction | None:
        if self.required_start is None:
            return None
        duration = self.required_duration
        if duration is None:
            return None
        return self.required_start + duration

    @property
    def color_facts(self) -> tuple[str | None, str | None, str | None, str | None]:
        return (
            self.color_primaries,
            self.color_transfer,
            self.color_matrix,
            self.color_range,
        )


@dataclass(frozen=True, slots=True)
class DecodeStreamFacts:
    """Fresh media facts of one video stream, as needed to bind a decoder.

    Built from a real media observation (never from the Project), so a changed
    file, raster, pixel aspect, display transform or colour interpretation is
    visible to the resolver before it decides which file to decode.
    """

    asset_id: str
    media_revision: str
    container_stream_index: int
    format_stream_id: int | None
    coded_width: int
    coded_height: int
    pixel_aspect_ratio: Fraction
    display_rotation_degrees_cw: int = 0
    mirrored_horizontally: bool = False
    color_primaries: str | None = None
    color_transfer: str | None = None
    color_matrix: str | None = None
    color_range: str | None = None
    presentation_start: Fraction = Fraction(0)
    duration: Fraction | None = None
    frame_rate_mode: str = "unknown"
    declared_frame_rate: Fraction | None = None
    codec: str | None = None
    bit_depth: int | None = None
    chroma_subsampling: str | None = None
    # Session-only consumer policy carried with the facts: a runtime preference
    # (``auto``/``force``/``off``) of the tab that owns the facts, never a
    # Project value.
    proxy_mode: ProxyMode = ProxyMode.AUTO

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(self.media_revision, str) or not self.media_revision:
            raise ValueError("media_revision must be a non-empty string")
        for name in ("container_stream_index", "coded_width", "coded_height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
        if self.coded_width < 1 or self.coded_height < 1:
            raise ValueError("the coded raster must be positive")
        if (
            not isinstance(self.pixel_aspect_ratio, Fraction)
            or self.pixel_aspect_ratio <= 0
        ):
            raise ValueError("pixel_aspect_ratio must be a positive Fraction")
        if self.display_rotation_degrees_cw not in (0, 90, 180, 270):
            raise ValueError("display rotation must be 0, 90, 180 or 270")
        if self.frame_rate_mode not in ("constant", "variable", "unknown"):
            raise ValueError("frame_rate_mode must be a cadence token")
        if not isinstance(self.proxy_mode, ProxyMode):
            raise TypeError("proxy_mode must be a ProxyMode")
        for name in ("codec", "chroma_subsampling"):
            value = getattr(self, name)
            if value is not None and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{name} must be a non-empty string or None")
        if self.bit_depth is not None and (
            isinstance(self.bit_depth, bool)
            or not isinstance(self.bit_depth, int)
            or self.bit_depth <= 0
        ):
            raise ValueError("bit_depth must be a positive integer or None")

    @property
    def display_transform(self) -> str:
        suffix = "-mirror" if self.mirrored_horizontally else ""
        return f"rotate-{self.display_rotation_degrees_cw}{suffix}"

    def original_facts(self, *, frame_count: int | None = None) -> ProxyMediaFacts:
        """The equivalence facts the original media currently presents."""

        return ProxyMediaFacts(
            presentation_start=self.presentation_start,
            duration=self.duration,
            frame_rate_mode=self.frame_rate_mode,
            declared_frame_rate=self.declared_frame_rate,
            frame_count=frame_count,
            display_transform=self.display_transform,
            pixel_aspect_ratio=self.pixel_aspect_ratio,
            color_primaries=self.color_primaries,
            color_transfer=self.color_transfer,
            color_matrix=self.color_matrix,
            color_range=self.color_range,
            coded_width=self.coded_width,
            coded_height=self.coded_height,
            cadence_complete=self.frame_rate_mode != "unknown",
            container_stream_index=self.container_stream_index,
        )

    def request(
        self,
        *,
        original_path: Path,
        required_start: Fraction | None = None,
        required_duration: Fraction | None = None,
        proxy_mode: ProxyMode | None = None,
    ) -> DecodeStreamRequest:
        return DecodeStreamRequest(
            asset_id=self.asset_id,
            original_path=original_path,
            media_revision=self.media_revision,
            container_stream_index=self.container_stream_index,
            format_stream_id=self.format_stream_id,
            coded_width=self.coded_width,
            coded_height=self.coded_height,
            pixel_aspect_ratio=self.pixel_aspect_ratio,
            display_rotation_degrees_cw=self.display_rotation_degrees_cw,
            mirrored_horizontally=self.mirrored_horizontally,
            color_primaries=self.color_primaries,
            color_transfer=self.color_transfer,
            color_matrix=self.color_matrix,
            color_range=self.color_range,
            required_start=required_start,
            required_duration=required_duration,
            proxy_mode=self.proxy_mode if proxy_mode is None else proxy_mode,
            original_facts=self.original_facts(),
        )


def decode_stream_facts(
    observed: object,
    *,
    asset_id: str | None = None,
    proxy_mode: ProxyMode = ProxyMode.AUTO,
) -> tuple[DecodeStreamFacts, ...]:
    """Derive the video streams of one real media observation.

    Only an observed (available) media value has physical facts; a missing or
    unresolved observation produces no facts, so no proxy can be bound to it.
    """

    revision_signature = getattr(observed, "revision_signature", None)
    if revision_signature is None:
        return ()
    identity = media_revision_identity(revision_signature)
    resolved_asset_id = asset_id or getattr(observed, "asset_id", None)
    if not isinstance(resolved_asset_id, str) or not resolved_asset_id:
        raise ValueError("an observed media value requires an asset id")
    colours = {
        getattr(colour, "container_stream_index", -1): colour
        for colour in getattr(observed, "video_color", ())
    }
    decode_facts = {
        getattr(item, "container_stream_index", -1): item
        for item in getattr(observed, "video_decode_facts", ())
    }
    facts: list[DecodeStreamFacts] = []
    for stream in revision_signature.physical_streams:
        kind = getattr(stream, "kind", None)
        if getattr(kind, "value", kind) != "video":
            continue
        coded_width = stream.coded_width_pixels
        coded_height = stream.coded_height_pixels
        if coded_width is None or coded_height is None:
            continue
        observed_color = colours.get(stream.container_stream_index)
        color = None if observed_color is None else observed_color.facts
        observed_decode = decode_facts.get(stream.container_stream_index)
        mode = getattr(stream.frame_rate_mode, "value", None)
        rate = getattr(stream, "frame_rate", None)
        facts.append(
            DecodeStreamFacts(
                asset_id=resolved_asset_id,
                media_revision=identity,
                container_stream_index=stream.container_stream_index,
                format_stream_id=stream.format_stream_id,
                coded_width=int(coded_width),
                coded_height=int(coded_height),
                pixel_aspect_ratio=Fraction(
                    1
                    if stream.pixel_aspect_ratio is None
                    else stream.pixel_aspect_ratio
                ),
                display_rotation_degrees_cw=(
                    0
                    if stream.display_transform is None
                    else int(stream.display_transform.rotation_degrees_cw)
                ),
                mirrored_horizontally=(
                    False
                    if stream.display_transform is None
                    else bool(stream.display_transform.mirrored_horizontally)
                ),
                color_primaries=None if color is None else color.primaries,
                color_transfer=None if color is None else color.transfer,
                color_matrix=None if color is None else color.matrix,
                color_range=(
                    None
                    if color is None or color.range is None
                    else color.range.value
                ),
                presentation_start=stream.first_presentation_time.to_fraction(),
                duration=(
                    None
                    if stream.duration is None
                    else stream.duration.to_fraction()
                ),
                frame_rate_mode=(
                    mode if mode in ("constant", "variable") else "unknown"
                ),
                declared_frame_rate=(
                    getattr(observed_decode, "declared_frame_rate", None)
                    if getattr(observed_decode, "declared_frame_rate", None)
                    is not None
                    else (
                        None
                        if rate is None
                        else Fraction(
                            int(rate.numerator), int(rate.denominator)
                        )
                    )
                ),
                codec=getattr(observed_decode, "codec", None),
                bit_depth=getattr(observed_decode, "bit_depth", None),
                chroma_subsampling=getattr(
                    observed_decode, "chroma_subsampling", None
                ),
                proxy_mode=proxy_mode,
            )
        )
    return tuple(facts)


@dataclass(frozen=True, slots=True)
class RuntimeDecodeBinding:
    """Typed decode source of one demand for one video stream."""

    source_kind: DecodeSourceKind
    path: Path
    original_asset_id: str
    original_media_revision: str
    decode_source_identity: str
    container_stream_index: int
    format_stream_id: int | None
    stream_kind: str
    coded_raster: tuple[int, int]
    pixel_aspect_ratio: Fraction
    display_transform: str
    decision: DecodeSourceDecision
    fallback_reason: DecodeFallbackReason | None = None
    proxy_binding_key: str | None = None
    proxy_revision: str | None = None
    proxy_spec: ProxySpec | None = None
    generator_version: int | None = None
    proxy_raster: tuple[int, int] | None = None
    proxy_state: ProxyState | None = None
    proxy_metadata: ProxyMetadata | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source_kind, DecodeSourceKind):
            raise TypeError("source_kind must be a DecodeSourceKind")
        object.__setattr__(self, "path", Path(self.path))
        if not isinstance(self.decision, DecodeSourceDecision):
            raise TypeError("decision must be a DecodeSourceDecision")
        if self.source_kind is DecodeSourceKind.PROXY:
            if self.fallback_reason is not None:
                raise ValueError("a proxy binding carries no fallback reason")
            if self.proxy_binding_key is None or self.proxy_revision is None:
                raise ValueError("a proxy binding carries its binding identity")
        elif self.decision is DecodeSourceDecision.ORIGINAL_FALLBACK:
            if self.fallback_reason is None:
                raise ValueError("a fallback binding carries a typed reason")
        elif self.fallback_reason is not None:
            raise ValueError("a plain original binding carries no fallback reason")

    @property
    def is_proxy(self) -> bool:
        return self.source_kind is DecodeSourceKind.PROXY

    @property
    def uses_fallback(self) -> bool:
        return self.decision is DecodeSourceDecision.ORIGINAL_FALLBACK


@dataclass(frozen=True, slots=True)
class _Verification:
    """One memoized proxy verification, stamped with the payload stat."""

    proxy_revision: str
    stamp: tuple[int, int]
    reason: DecodeFallbackReason | None
    metadata: ProxyMetadata | None


def media_revision_identity(baseline: object) -> str:
    """Stable revision identity of one expected-media baseline.

    The identity covers exactly the facts a stale proxy must not survive: file
    identity, size, modification time and every physical stream signature. It is
    a runtime digest, never a persisted field.
    """

    parts: list[str] = [
        str(getattr(baseline, "signature_kind", "")),
        str(getattr(baseline, "file_identity", "")),
        str(getattr(baseline, "size_bytes", "")),
        str(getattr(baseline, "modified_time_ns", "")),
    ]
    for stream in getattr(baseline, "physical_streams", ()):  # pragma: no branch
        # Only physical, header-derived facts enter the identity. Cadence and
        # measured duration are *evidence levels* of the same file: a full scan
        # replacing an unknown provisional cadence must not look like a new
        # media revision, or every finished verification would invalidate the
        # proxy (and the in-flight Preview frame) for an unchanged file.
        parts.append(
            "|".join(
                (
                    str(stream.container_stream_index),
                    str(stream.format_stream_id),
                    str(getattr(stream.kind, "value", stream.kind)),
                    str(stream.time_base),
                    str(stream.first_presentation_time.to_fraction()),
                    str(stream.presentation_offset.to_fraction()),
                    str(stream.display_transform),
                    str(stream.coded_width_pixels),
                    str(stream.coded_height_pixels),
                    str(stream.pixel_aspect_ratio),
                    str(stream.sample_rate),
                    str(stream.channel_count),
                )
            )
        )
    payload = "\n".join(parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class RuntimeDecodeSourceResolver:
    """Single runtime owner of original/proxy decode-source decisions."""

    def __init__(
        self,
        proxy_owner: ProxyMediaOwner,
        *,
        supported_generator_version: int = PROXY_GENERATOR_VERSION,
        max_verifications: int = MAX_CACHED_SOURCE_VERIFICATIONS,
    ) -> None:
        if not isinstance(proxy_owner, ProxyMediaOwner):
            raise TypeError("proxy_owner must be a ProxyMediaOwner")
        if (
            isinstance(supported_generator_version, bool)
            or not isinstance(supported_generator_version, int)
            or supported_generator_version < 1
        ):
            raise ValueError("supported_generator_version must be positive")
        if (
            isinstance(max_verifications, bool)
            or not isinstance(max_verifications, int)
            or max_verifications < 1
        ):
            raise ValueError("max_verifications must be positive")
        self._lock = RLock()
        self._proxy_owner = proxy_owner
        self._supported_generator_version = supported_generator_version
        self._max_verifications = max_verifications
        self._max_bindings = MAX_CACHED_BINDINGS
        self._max_normalized = MAX_CACHED_NORMALIZED_PATHS
        self._verifications: dict[str, _Verification] = {}
        self._revisions: dict[str, str] = {}
        self._decisions: dict[str, str] = {}
        # Bindings of one exact (path spelling, revision, proxy spec) and the
        # normalized path of one spelling.  Both are pure derivations of their
        # inputs; caching them keeps a steady Program Preview demand from
        # resolving the same filesystem path again for every displayed frame.
        self._bindings: dict[tuple[str, str, str], ProxyBinding] = {}
        self._normalized: dict[str, str] = {}
        self._epoch = 0
        self._proxy_uses = 0
        self._fallbacks = 0
        self._checksum_rejections = 0
        self._fact_rejections = 0
        self._revision_invalidations = 0

    @property
    def proxy_owner(self) -> ProxyMediaOwner:
        return self._proxy_owner

    @property
    def epoch(self) -> int:
        """Monotone counter that changes whenever a decode decision changes.

        Preview uses it to re-submit a value-identical demand after a proxy
        becomes usable (or stops being usable) instead of waiting for a Project
        change that can never happen for runtime-only state.
        """

        with self._lock:
            return self._epoch

    def diagnostics(self) -> dict[str, int]:
        with self._lock:
            return {
                "epoch": self._epoch,
                "proxy_uses": self._proxy_uses,
                "fallbacks": self._fallbacks,
                "checksum_rejections": self._checksum_rejections,
                "fact_rejections": self._fact_rejections,
                "revision_invalidations": self._revision_invalidations,
                "cached_verifications": len(self._verifications),
            }

    def note_original_revision(
        self,
        original_path: Path,
        media_revision: str,
    ) -> None:
        """Record the current original revision; a change drops old proxies."""

        if not isinstance(media_revision, str) or not media_revision:
            raise ValueError("media_revision must be a non-empty string")
        path = Path(original_path)
        key = self._normalized_path_of(path)
        with self._lock:
            previous = self._revisions.get(key)
            self._revisions[key] = media_revision
        if previous is not None and previous != media_revision:
            self._invalidate_path(path, key)

    def _normalized_path_of(self, path: Path) -> str:
        """Normalized identity of one path spelling (bounded memo)."""

        raw = str(path)
        with self._lock:
            cached = self._normalized.get(raw)
        if cached is not None:
            return cached
        key = _normalized(path)
        with self._lock:
            while len(self._normalized) >= self._max_normalized:
                self._normalized.pop(next(iter(self._normalized)))
            self._normalized[raw] = key
        return key

    def _binding_for(
        self,
        request: DecodeStreamRequest,
        spec: ProxySpec,
    ) -> ProxyBinding:
        """The binding of one request and spec, derived once per identity."""

        cache_key = (
            str(request.original_path),
            request.media_revision,
            spec.identity,
        )
        with self._lock:
            cached = self._bindings.get(cache_key)
        if cached is not None and cached.spec == spec:
            return cached
        binding = ProxyBinding(
            request.original_path,
            request.media_revision,
            spec,
        )
        with self._lock:
            while len(self._bindings) >= self._max_bindings:
                self._bindings.pop(next(iter(self._bindings)))
            self._bindings[cache_key] = binding
        return binding

    def bind(self, request: DecodeStreamRequest) -> RuntimeDecodeBinding:
        """Resolve the decode source of one video demand."""

        if not isinstance(request, DecodeStreamRequest):
            raise TypeError("request must be a DecodeStreamRequest")
        self.note_original_revision(request.original_path, request.media_revision)
        plan = request.proxy_spec_plan()
        if plan.spec is None:
            return self._original(
                request,
                DecodeSourceDecision.ORIGINAL_FALLBACK,
                DecodeFallbackReason.PROXY_SPEC_UNSUPPORTED,
                record_state=None,
            )
        binding = self._binding_for(request, plan.spec)
        decision_key = self._decision_key(request, binding)
        if request.proxy_mode is ProxyMode.OFF:
            # The consumer switched the proxy policy off: its demands never use
            # a proxy, whether or not one is already cached. The artefact stays
            # on disk for other consumers and for a later AUTO/FORCE choice.
            return self._original(
                request,
                DecodeSourceDecision.ORIGINAL_FALLBACK,
                DecodeFallbackReason.PROXY_DISABLED,
                record_state=None,
                decision_key=decision_key,
            )
        if self._proxy_owner.directory is None:
            return self._original(
                request,
                DecodeSourceDecision.ORIGINAL_FALLBACK,
                DecodeFallbackReason.PROXY_NO_DIRECTORY,
                record_state=None,
                decision_key=decision_key,
            )
        record = self._proxy_owner.record(binding)
        if record.state is not ProxyState.READY:
            reason = _reason_for_state(record.state)
            return self._original(
                request,
                DecodeSourceDecision.ORIGINAL_FALLBACK,
                reason,
                record_state=record.state,
                decision_key=decision_key,
            )
        if record.metadata is None:  # pragma: no cover - defensive
            return self._original(
                request,
                DecodeSourceDecision.ORIGINAL_FALLBACK,
                DecodeFallbackReason.PROXY_METADATA_INVALID,
                record_state=record.state,
                decision_key=decision_key,
            )
        metadata = record.metadata
        path = record.path
        assert path is not None
        verification = self._verify(binding, metadata, path, request)
        if verification.reason is not None:
            return self._original(
                request,
                DecodeSourceDecision.ORIGINAL_FALLBACK,
                verification.reason,
                record_state=record.state,
                decision_key=decision_key,
            )
        result = RuntimeDecodeBinding(
            source_kind=DecodeSourceKind.PROXY,
            path=path,
            original_asset_id=request.asset_id,
            original_media_revision=request.media_revision,
            decode_source_identity=(
                f"proxy:{binding.key}:{metadata.proxy_revision}"
            ),
            container_stream_index=metadata.facts.container_stream_index,
            format_stream_id=None,
            stream_kind="video",
            coded_raster=(
                metadata.facts.coded_width,
                metadata.facts.coded_height,
            ),
            pixel_aspect_ratio=metadata.facts.pixel_aspect_ratio,
            display_transform=metadata.facts.display_transform,
            decision=DecodeSourceDecision.PROXY,
            proxy_binding_key=binding.key,
            proxy_revision=metadata.proxy_revision,
            proxy_spec=metadata.spec,
            generator_version=metadata.generator_version,
            proxy_raster=(metadata.facts.coded_width, metadata.facts.coded_height),
            proxy_state=record.state,
            proxy_metadata=metadata,
        )
        self._publish_decision(decision_key, result)
        return result

    def proxy_record(self, request: DecodeStreamRequest) -> ProxyRecord | None:
        """The proxy record of one stream, for Media Panel status projection."""

        plan = request.proxy_spec_plan()
        if plan.spec is None:
            return None
        binding = self._binding_for(request, plan.spec)
        return self._proxy_owner.record(binding)

    def close(self) -> None:
        with self._lock:
            self._verifications.clear()
            self._revisions.clear()
            self._decisions.clear()
            self._bindings.clear()
            self._normalized.clear()

    def _decision_key(
        self,
        request: DecodeStreamRequest,
        binding: ProxyBinding,
    ) -> str:
        return f"{request.asset_id}|{binding.key}"

    def _publish_decision(
        self,
        decision_key: str,
        result: RuntimeDecodeBinding,
    ) -> None:
        signature = (
            f"{result.source_kind.value}|{result.decode_source_identity}|"
            f"{result.decision.value}|"
            f"{_fallback_token(result.fallback_reason)}"
        )
        with self._lock:
            previous = self._decisions.get(decision_key)
            self._decisions[decision_key] = signature
            changed = previous != signature
            if result.is_proxy:
                self._proxy_uses += 1
            if result.uses_fallback:
                self._fallbacks += 1
            if changed:
                self._epoch += 1

    def _original(
        self,
        request: DecodeStreamRequest,
        decision: DecodeSourceDecision,
        reason: DecodeFallbackReason | None,
        *,
        record_state: ProxyState | None,
        decision_key: str | None = None,
    ) -> RuntimeDecodeBinding:
        result = RuntimeDecodeBinding(
            source_kind=DecodeSourceKind.ORIGINAL,
            path=request.original_path,
            original_asset_id=request.asset_id,
            original_media_revision=request.media_revision,
            decode_source_identity=(
                f"original:{request.asset_id}:{request.media_revision}"
            ),
            container_stream_index=request.container_stream_index,
            format_stream_id=request.format_stream_id,
            stream_kind="video",
            coded_raster=(request.coded_width, request.coded_height),
            pixel_aspect_ratio=request.pixel_aspect_ratio,
            display_transform=request.display_transform,
            decision=decision,
            fallback_reason=(
                reason
                if decision is DecodeSourceDecision.ORIGINAL_FALLBACK
                else None
            ),
            proxy_state=record_state,
        )
        if decision_key is not None:
            self._publish_decision(decision_key, result)
        return result

    def _invalidate_path(self, path: Path, key: str) -> None:
        self._proxy_owner.invalidate(path)
        with self._lock:
            # Every verification and decision may now be wrong: the original
            # media file behind them changed. The epoch bump makes a live
            # Preview re-submit its current demand instead of keeping the old
            # proxy-or-original decision.
            self._verifications.clear()
            self._decisions.clear()
            self._revision_invalidations += 1
            self._epoch += 1

    def _verify(
        self,
        binding: ProxyBinding,
        metadata: ProxyMetadata,
        path: Path,
        request: DecodeStreamRequest,
    ) -> _Verification:
        if metadata.spec.generator_version != self._supported_generator_version:
            return _Verification(
                metadata.proxy_revision,
                (0, 0),
                DecodeFallbackReason.PROXY_SPEC_UNSUPPORTED,
                None,
            )
        try:
            stat_result = path.stat()
        except OSError:
            return _Verification(
                metadata.proxy_revision,
                (0, 0),
                DecodeFallbackReason.PROXY_STALE,
                None,
            )
        stamp = (int(stat_result.st_size), int(stat_result.st_mtime_ns))
        checksum_ok = self._checksum_matches(binding, metadata, path, stamp)
        if checksum_ok is not True:
            return _Verification(
                metadata.proxy_revision,
                stamp,
                (
                    checksum_ok
                    if isinstance(checksum_ok, DecodeFallbackReason)
                    else DecodeFallbackReason.PROXY_CHECKSUM_MISMATCH
                ),
                None,
            )
        # Fact and range checks are cheap and depend on *this* request, so they
        # are always re-evaluated instead of being memoized.
        original_facts = request.original_facts or metadata.original_facts
        equivalence = compare_proxy_facts(original_facts, metadata.facts)
        if not equivalence.compatible:
            with self._lock:
                self._fact_rejections += 1
            return _Verification(
                metadata.proxy_revision,
                stamp,
                DecodeFallbackReason.PROXY_FACTS_INCOMPATIBLE,
                None,
            )
        if not _covers_request(metadata.facts, request):
            return _Verification(
                metadata.proxy_revision,
                stamp,
                DecodeFallbackReason.PROXY_RANGE_INSUFFICIENT,
                None,
            )
        return _Verification(metadata.proxy_revision, stamp, None, metadata)

    def _checksum_matches(
        self,
        binding: ProxyBinding,
        metadata: ProxyMetadata,
        path: Path,
        stamp: tuple[int, int],
    ) -> bool | DecodeFallbackReason:
        cached = self._verifications.get(binding.key)
        if (
            cached is not None
            and cached.proxy_revision == metadata.proxy_revision
            and cached.stamp == stamp
        ):
            return cached.reason is None
        if stamp[0] != metadata.byte_size:
            self._store_checksum(binding.key, metadata, stamp, False)
            return DecodeFallbackReason.PROXY_CHECKSUM_MISMATCH
        matched = sha256_file(path) == metadata.payload_checksum
        if not matched:
            with self._lock:
                self._checksum_rejections += 1
        self._store_checksum(binding.key, metadata, stamp, matched)
        return matched

    def _store_checksum(
        self,
        key: str,
        metadata: ProxyMetadata,
        stamp: tuple[int, int],
        matched: bool,
    ) -> None:
        verification = _Verification(
            metadata.proxy_revision,
            stamp,
            None if matched else DecodeFallbackReason.PROXY_CHECKSUM_MISMATCH,
            None,
        )
        with self._lock:
            self._verifications.pop(key, None)
            self._verifications[key] = verification
            while len(self._verifications) > self._max_verifications:
                oldest = next(iter(self._verifications))
                del self._verifications[oldest]


def _fallback_token(reason: DecodeFallbackReason | None) -> str | None:
    return None if reason is None else reason.value


def _covers_request(
    facts: ProxyMediaFacts,
    request: DecodeStreamRequest,
) -> bool:
    required_end = request.required_end
    if required_end is None:
        return True
    duration = facts.duration
    if duration is None:
        return False
    frame_duration = facts.frame_duration or Fraction(0)
    # The proxy is a rebaseable copy of the same asset origin, so the required
    # relative source range must fit inside its duration (one frame of tail
    # tolerance covers the documented frame-count tolerance).
    return required_end <= duration + frame_duration


def _reason_for_state(state: ProxyState) -> DecodeFallbackReason:
    if state is ProxyState.GENERATING:
        return DecodeFallbackReason.PROXY_GENERATING
    if state is ProxyState.FAILED:
        return DecodeFallbackReason.PROXY_FAILED
    if state is ProxyState.STALE:
        return DecodeFallbackReason.PROXY_STALE
    return DecodeFallbackReason.PROXY_UNAVAILABLE


def _normalized(path: Path) -> str:
    try:
        return str(Path(path).resolve(strict=False)).replace("\\", "/").lower()
    except OSError:  # pragma: no cover - defensive
        return str(path).replace("\\", "/").lower()


def _file_identity(stat_result: object) -> str | None:
    device = getattr(stat_result, "st_dev", None)
    inode = getattr(stat_result, "st_ino", None)
    if (
        isinstance(device, bool)
        or not isinstance(device, int)
        or isinstance(inode, bool)
        or not isinstance(inode, int)
    ):
        return None
    return f"{device}:{inode}"


class TimelineFilmstripDecodeSourceAdapter:
    """The filmstrip decode-source port over the one runtime resolver.

    This is the *only* bridge between ``movix.media``'s filmstrip owner and
    ``RuntimeDecodeSourceResolver``: it runs on the owner's worker thread, once
    per work, and produces either the verified proxy binding (with the exact
    derived-file facts the shared sampler must validate) or the original
    binding with the resolver's typed fallback reason. It never writes the
    Project and never blocks a consumer on a proxy.
    """

    def __init__(self, resolver: RuntimeDecodeSourceResolver) -> None:
        if not isinstance(resolver, RuntimeDecodeSourceResolver):
            raise TypeError(
                "resolver must be a RuntimeDecodeSourceResolver"
            )
        self._resolver = resolver

    @property
    def resolver(self) -> RuntimeDecodeSourceResolver:
        return self._resolver

    def resolve_filmstrip_decode_source(
        self,
        identity: TimelineFilmstripSampleIdentity,
        *,
        original_path: Path,
        latest_source_time: Time,
        proxy_mode: ProxyMode = ProxyMode.AUTO,
    ) -> TimelineFilmstripDecodeBinding | None:
        """Bind one filmstrip work to its physical decode source."""

        stream_facts = identity.stream_facts
        if stream_facts is None:
            return None
        try:
            request = _filmstrip_decode_request(
                identity,
                stream_facts,
                original_path=original_path,
                latest_source_time=latest_source_time,
                proxy_mode=proxy_mode,
            )
        except (TypeError, ValueError):
            return None
        try:
            binding = self._resolver.bind(request)
        except Exception:
            # A resolver failure is never a Timeline failure: the original path
            # is still the correct decode source for this sample.
            return None
        revision = media_revision_identity(identity.revision_signature)
        derived_width = identity.display_width_pixels
        derived_height = identity.display_height_pixels
        if not binding.is_proxy:
            return TimelineFilmstripDecodeBinding(
                kind=TimelineFilmstripDecodeSourceKind.ORIGINAL,
                source_identity=binding.decode_source_identity,
                original_media_revision=revision,
                stream_binding=identity.binding,
                raster_scale=Fraction(1),
                derived_width_pixels=derived_width,
                derived_height_pixels=derived_height,
                fallback_reason=(
                    None
                    if binding.fallback_reason is None
                    else binding.fallback_reason.value
                ),
            )
        metadata = binding.proxy_metadata
        if metadata is None:  # pragma: no cover - resolver invariant
            return TimelineFilmstripDecodeBinding.original(identity)
        try:
            stat_result = binding.path.stat()
        except OSError:
            return TimelineFilmstripDecodeBinding.original(
                identity,
                fallback_reason=DecodeFallbackReason.PROXY_STALE.value,
            )
        proxy_facts = metadata.facts
        frame_rate = None
        if (
            proxy_facts.declared_frame_rate is not None
            and proxy_facts.frame_rate_mode == "constant"
        ):
            rate = proxy_facts.declared_frame_rate
            frame_rate = FrameRate(rate.numerator, rate.denominator)
        try:
            decode_file = SampleDecodeFile(
                path=binding.path,
                kind=FILMSTRIP_DECODE_SOURCE_PROXY,
                byte_size=int(stat_result.st_size),
                modified_time_ns=int(stat_result.st_mtime_ns),
                coded_width_pixels=proxy_facts.coded_width,
                coded_height_pixels=proxy_facts.coded_height,
                pixel_aspect_ratio=proxy_facts.pixel_aspect_ratio,
                first_presentation_time=Time.seconds(
                    proxy_facts.presentation_start
                ),
                duration=(
                    None
                    if proxy_facts.duration is None
                    else Time.seconds(proxy_facts.duration)
                ),
                frame_rate=frame_rate,
                display_transform=identity.display_transform,
                file_identity=_file_identity(stat_result),
            )
            return TimelineFilmstripDecodeBinding(
                kind=TimelineFilmstripDecodeSourceKind.PROXY,
                source_identity=binding.decode_source_identity,
                original_media_revision=revision,
                stream_binding=identity.binding,
                raster_scale=Fraction(
                    proxy_facts.coded_height,
                    max(stream_facts.coded_height_pixels, 1),
                ),
                derived_width_pixels=derived_width,
                derived_height_pixels=derived_height,
                decode_file=decode_file,
                proxy_revision=metadata.proxy_revision,
                proxy_spec=metadata.spec,
                generator_version=metadata.generator_version,
            )
        except (TypeError, ValueError, ZeroDivisionError):
            return TimelineFilmstripDecodeBinding.original(
                identity,
                fallback_reason=DecodeFallbackReason.PROXY_STALE.value,
            )


def _filmstrip_decode_request(
    identity: TimelineFilmstripSampleIdentity,
    stream_facts: TimelineFilmstripStreamFacts,
    *,
    original_path: Path,
    latest_source_time: Time,
    proxy_mode: ProxyMode = ProxyMode.AUTO,
) -> DecodeStreamRequest:
    """The resolver request of one filmstrip work at its latest sample."""

    facts = DecodeStreamFacts(
        asset_id=identity.asset_id,
        media_revision=media_revision_identity(identity.revision_signature),
        container_stream_index=stream_facts.container_stream_index,
        format_stream_id=stream_facts.format_stream_id,
        coded_width=stream_facts.coded_width_pixels,
        coded_height=stream_facts.coded_height_pixels,
        pixel_aspect_ratio=stream_facts.pixel_aspect_ratio,
        display_rotation_degrees_cw=(
            stream_facts.display_rotation_degrees_cw
        ),
        mirrored_horizontally=stream_facts.mirrored_horizontally,
        color_primaries=stream_facts.color_primaries,
        color_transfer=stream_facts.color_transfer,
        color_matrix=stream_facts.color_matrix,
        color_range=stream_facts.color_range,
        presentation_start=stream_facts.presentation_start.to_fraction(),
        duration=(
            None
            if stream_facts.duration is None
            else stream_facts.duration.to_fraction()
        ),
        frame_rate_mode=stream_facts.frame_rate_mode,
        declared_frame_rate=stream_facts.declared_frame_rate,
        proxy_mode=proxy_mode,
    )
    relative = (
        latest_source_time.to_fraction()
        - identity.presentation_offset.to_fraction()
    )
    if relative < 0:
        relative = Fraction(0)
    return facts.request(
        original_path=original_path,
        required_start=relative,
        required_duration=Fraction(0),
    )


__all__ = [
    "DecodeFallbackReason",
    "DecodeStreamFacts",
    "DecodeSourceDecision",
    "DecodeSourceKind",
    "DecodeStreamRequest",
    "MAX_CACHED_SOURCE_VERIFICATIONS",
    "ORIGINAL_DECODE_SOURCE_KIND",
    "PROXY_DECODE_SOURCE_KIND",
    "RuntimeDecodeBinding",
    "RuntimeDecodeSourceResolver",
    "TimelineFilmstripDecodeSourceAdapter",
    "decode_stream_facts",
    "media_revision_identity",
]
