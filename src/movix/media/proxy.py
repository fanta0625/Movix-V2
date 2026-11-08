"""Runtime proxy media for heavy sources (4K and above).

Owner: ``movix.media``. A proxy is a derived, deletable, *runtime* artefact: it
lets Preview, Timeline thumbnails and background analysis decode a small,
editing-friendly file instead of a long-GOP 4K original. It is never a Project
fact:

* the original Asset remains the only engineering media identity; no proxy path,
  state or parameter ever enters the Project, history, dirty, revision or
  recovery state, and this module has no Project dependency at all;
* Export always reads the original media with the full-quality path, so a
  proxy can never change exported pixels, timing or colour;
* every proxy is bound to the original media revision **and** the generator
  version and parameters that produced it; when the original changes, the proxy
  becomes invalid immediately and is never used to stand in for the new file;
* a proxy is only ever *usable* after its own file was probed again and the
  resulting facts were proven equivalent to the original media. A proxy whose
  metadata is missing, truncated, checksum-mismatched or fact-incompatible is a
  typed state and can never supply "wrong but plausible" pixels;
* generation failure keeps the original path in use. A failed or missing proxy
  is a typed state, never a silent fallback to a second production route;
* the cache directory has an explicit byte quota with least-recently-used
  eviction, and deleting it only costs re-generation.

The encoder is an injected, cancellable callable (see
:func:`generate_proxy_media`), so this module never blocks a UI thread and never
runs two decoders for one preview.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
from threading import Event, RLock
from uuid import uuid4

from .probe import (
    CadenceProbeMode,
    MediaProbe,
    ProbedVideoStream,
    probe_local_media,
)

PROXY_GENERATOR_VERSION = 1
"""Implementation version of the proxy generator and its parameters.

Any change to the encode ladder, container, decoder or filter graph must bump
this, which invalidates every proxy produced by the older implementation.
"""

PROXY_TRIGGER_MIN_PIXELS = 3840 * 2160
"""Smallest source raster (in pixels) that asks for a proxy (4K and above)."""

PROXY_MAX_GOP_FRAMES = 15
"""Longest GOP a proxy may contain: seeking must stay editing-friendly."""

PROXY_PRIMARY_HEIGHT = 720
PROXY_FALLBACK_HEIGHT = 540
PROXY_CODEC = "h264"
DEFAULT_PROXY_QUOTA_BYTES = 8 * 1024 * 1024 * 1024
PROXY_FRAME_COUNT_TOLERANCE = 1
"""Largest accepted tail difference between original and proxy frame counts."""

_PROXY_SUFFIX = ".proxy.mp4"
_METADATA_SUFFIX = ".proxy.json"
_TEMPORARY_SUFFIX = ".tmp"
PROXY_METADATA_VERSION = 2


class ProxyState(str, Enum):
    """Closed lifecycle of one runtime proxy."""

    UNAVAILABLE = "unavailable"
    GENERATING = "generating"
    READY = "ready"
    FAILED = "failed"
    STALE = "stale"


class ProxyGenerationError(RuntimeError):
    """Typed failure of one proxy generation run.

    The message is the stable failure token, so callers record it as the typed
    ``failed`` state instead of inventing a second product route. A cancelled
    run is reported with :data:`PROXY_GENERATION_CANCELLED`.
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail or code


PROXY_GENERATION_CANCELLED = "proxy_generation_cancelled"
PROXY_GENERATION_ENCODE_FAILED = "proxy_generation_encode_failed"
PROXY_GENERATION_PROBE_FAILED = "proxy_generation_probe_failed"
PROXY_GENERATION_NOT_EQUIVALENT = "proxy_generation_not_equivalent"


@dataclass(frozen=True, slots=True)
class ProxySpec:
    """Exact encode specification of one proxy."""

    target_height: int
    codec: str = PROXY_CODEC
    gop_frames: int = PROXY_MAX_GOP_FRAMES
    generator_version: int = PROXY_GENERATOR_VERSION

    def __post_init__(self) -> None:
        for name, value in (
            ("target_height", self.target_height),
            ("gop_frames", self.gop_frames),
            ("generator_version", self.generator_version),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be positive")
        if not isinstance(self.codec, str) or not self.codec:
            raise ValueError("codec must be a non-empty string")
        if self.gop_frames > PROXY_MAX_GOP_FRAMES:
            raise ValueError("proxy GOP must stay editing-friendly (<= 15)")
        if self.target_height not in (
            PROXY_PRIMARY_HEIGHT,
            PROXY_FALLBACK_HEIGHT,
        ):
            raise ValueError("proxy target height must be 720 or 540")

    @property
    def identity(self) -> str:
        """Stable digest of every encode parameter."""

        payload = (
            f"{self.codec}|{self.target_height}|{self.gop_frames}|"
            f"{self.generator_version}"
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ProxyMediaFacts:
    """Probed facts of one video file, used to prove proxy equivalence.

    The facts are the *consumable* media contract: where presentation starts,
    how long it is, how many frames it carries, its cadence, display transform,
    pixel aspect ratio and colour interpretation. They deliberately exclude
    everything a proxy may legitimately change: coded raster, bitrate, codec,
    GOP structure and (within one frame) the tail frame count.
    """

    presentation_start: Fraction
    duration: Fraction | None
    frame_rate_mode: str
    declared_frame_rate: Fraction | None
    frame_count: int | None
    display_transform: str
    pixel_aspect_ratio: Fraction
    color_primaries: str | None
    color_transfer: str | None
    color_matrix: str | None
    color_range: str | None
    coded_width: int
    coded_height: int
    cadence_complete: bool = True
    container_stream_index: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.presentation_start, Fraction):
            raise TypeError("presentation_start must be a Fraction")
        if self.duration is not None and not isinstance(self.duration, Fraction):
            raise TypeError("duration must be a Fraction or None")
        if self.duration is not None and self.duration <= 0:
            raise ValueError("duration must be positive")
        if self.frame_rate_mode not in ("constant", "variable", "unknown"):
            raise ValueError("frame_rate_mode must be a cadence token")
        if self.declared_frame_rate is not None:
            if not isinstance(self.declared_frame_rate, Fraction):
                raise TypeError("declared_frame_rate must be a Fraction or None")
            if self.declared_frame_rate <= 0:
                raise ValueError("declared_frame_rate must be positive")
        if self.frame_count is not None and (
            isinstance(self.frame_count, bool) or self.frame_count < 0
        ):
            raise ValueError("frame_count must be a non-negative integer or None")
        if not isinstance(self.display_transform, str):
            raise TypeError("display_transform must be a string token")
        if (
            not isinstance(self.pixel_aspect_ratio, Fraction)
            or self.pixel_aspect_ratio <= 0
        ):
            raise ValueError("pixel_aspect_ratio must be a positive Fraction")
        for name in ("color_primaries", "color_transfer", "color_matrix",
                     "color_range"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a string or None")
        for name in ("coded_width", "coded_height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if not isinstance(self.cadence_complete, bool):
            raise TypeError("cadence_complete must be a boolean")
        if (
            isinstance(self.container_stream_index, bool)
            or not isinstance(self.container_stream_index, int)
            or self.container_stream_index < 0
        ):
            raise ValueError(
                "container_stream_index must be a non-negative integer"
            )

    @property
    def pts_monotonic(self) -> bool:
        """Whether a complete scan proved strictly increasing presentation PTS."""

        return self.cadence_complete and self.frame_rate_mode != "unknown"

    @property
    def frame_duration(self) -> Fraction | None:
        rate = self.declared_frame_rate
        if rate is not None and rate > 0:
            return 1 / rate
        if self.duration is not None and self.frame_count:
            return self.duration / self.frame_count
        return None

    def payload(self) -> dict[str, object]:
        return {
            "presentation_start": _fraction_payload(self.presentation_start),
            "duration": _optional_fraction_payload(self.duration),
            "frame_rate_mode": self.frame_rate_mode,
            "declared_frame_rate": _optional_fraction_payload(
                self.declared_frame_rate
            ),
            "frame_count": self.frame_count,
            "display_transform": self.display_transform,
            "pixel_aspect_ratio": _fraction_payload(self.pixel_aspect_ratio),
            "color_primaries": self.color_primaries,
            "color_transfer": self.color_transfer,
            "color_matrix": self.color_matrix,
            "color_range": self.color_range,
            "coded_width": self.coded_width,
            "coded_height": self.coded_height,
            "cadence_complete": self.cadence_complete,
            "container_stream_index": self.container_stream_index,
        }

    @classmethod
    def from_payload(cls, payload: object) -> ProxyMediaFacts:
        if not isinstance(payload, dict):
            raise ValueError("proxy facts must be an object")
        try:
            return cls(
                presentation_start=_fraction_value(payload["presentation_start"]),
                duration=_optional_fraction_value(payload["duration"]),
                frame_rate_mode=str(payload["frame_rate_mode"]),
                declared_frame_rate=_optional_fraction_value(
                    payload["declared_frame_rate"]
                ),
                frame_count=_optional_int(payload["frame_count"]),
                display_transform=str(payload["display_transform"]),
                pixel_aspect_ratio=_fraction_value(payload["pixel_aspect_ratio"]),
                color_primaries=_optional_str(payload["color_primaries"]),
                color_transfer=_optional_str(payload["color_transfer"]),
                color_matrix=_optional_str(payload["color_matrix"]),
                color_range=_optional_str(payload["color_range"]),
                coded_width=int(payload["coded_width"]),
                coded_height=int(payload["coded_height"]),
                cadence_complete=bool(payload["cadence_complete"]),
                container_stream_index=int(payload["container_stream_index"]),
            )
        except (KeyError, TypeError) as error:
            raise ValueError("proxy facts payload is incomplete") from error


@dataclass(frozen=True, slots=True)
class ProxyEquivalence:
    """Result of comparing original and proxy facts."""

    compatible: bool
    mismatches: tuple[str, ...]
    presentation_start_shift: Fraction
    duration_delta: Fraction

    def __post_init__(self) -> None:
        if not isinstance(self.compatible, bool):
            raise TypeError("compatible must be a boolean")
        if self.compatible and self.mismatches:
            raise ValueError("a compatible proxy has no mismatches")


def proxy_facts_from_probe(
    probe: MediaProbe,
    *,
    container_stream_index: int = 0,
    frame_count: int | None = None,
) -> ProxyMediaFacts:
    """Extract the equivalence facts of one probed video stream."""

    if not isinstance(probe, MediaProbe):
        raise TypeError("probe must be a MediaProbe")
    stream = None
    for candidate in probe.streams:
        if candidate.container_stream_index != container_stream_index:
            continue
        if isinstance(candidate, ProbedVideoStream):
            stream = candidate
            break
    if stream is None:
        raise ValueError(
            f"Probe has no video stream at index {container_stream_index}"
        )
    diagnostics = [
        diagnostic
        for diagnostic in probe.diagnostics
        if diagnostic.code == "cadence_scan_result"
        and diagnostic.container_stream_index == container_stream_index
    ]
    if probe.cadence_probe_mode is CadenceProbeMode.FULL_SCAN:
        cadence_complete = bool(diagnostics) and all(
            dict(diagnostic.details).get("complete") == "true"
            for diagnostic in diagnostics
        )
    else:
        cadence_complete = False
    rate = stream.frame_rate
    declared = None if rate is None else Fraction(rate.numerator, rate.denominator)
    transform = stream.display_transform
    return ProxyMediaFacts(
        presentation_start=stream.first_presentation_time.to_fraction(),
        duration=None if stream.duration is None else stream.duration.to_fraction(),
        frame_rate_mode=stream.frame_rate_mode.value,
        declared_frame_rate=declared,
        frame_count=frame_count,
        display_transform=_display_transform_token(transform),
        pixel_aspect_ratio=(
            Fraction(1)
            if stream.pixel_aspect_ratio is None
            else stream.pixel_aspect_ratio
        ),
        color_primaries=stream.color.primaries,
        color_transfer=stream.color.transfer,
        color_matrix=stream.color.matrix,
        color_range=(
            None if stream.color.range is None else stream.color.range.value
        ),
        coded_width=int(stream.coded_width_pixels or 0),
        coded_height=int(stream.coded_height_pixels or 0),
        cadence_complete=cadence_complete,
        container_stream_index=stream.container_stream_index,
    )


def compare_proxy_facts(
    original: ProxyMediaFacts,
    proxy: ProxyMediaFacts,
) -> ProxyEquivalence:
    """Prove that a proxy presents the same consumable media as the original.

    Everything a proxy may change (coded raster, bitrate, codec, GOP structure
    and, within one frame, its tail frame count) is excluded. Everything a
    consumer depends on (presentation start mapping, duration, cadence, display
    transform, pixel aspect ratio and colour interpretation) must match.
    """

    if not isinstance(original, ProxyMediaFacts):
        raise TypeError("original must be ProxyMediaFacts")
    if not isinstance(proxy, ProxyMediaFacts):
        raise TypeError("proxy must be ProxyMediaFacts")
    mismatches: list[str] = []
    if not proxy.pts_monotonic:
        mismatches.append("presentation_pts_not_monotonic")
    if proxy.frame_rate_mode not in ("constant", "variable"):
        mismatches.append("proxy_cadence_unknown")
    if (
        original.frame_rate_mode != "unknown"
        and original.frame_rate_mode != proxy.frame_rate_mode
    ):
        mismatches.append("frame_rate_mode")
    if (
        original.declared_frame_rate is not None
        and proxy.declared_frame_rate is not None
        and original.declared_frame_rate != proxy.declared_frame_rate
    ):
        mismatches.append("declared_frame_rate")
    if original.display_transform != proxy.display_transform:
        mismatches.append("display_transform")
    if original.pixel_aspect_ratio != proxy.pixel_aspect_ratio:
        mismatches.append("pixel_aspect_ratio")
    for name in ("color_primaries", "color_transfer", "color_matrix",
                 "color_range"):
        if getattr(original, name) != getattr(proxy, name):
            mismatches.append(name)
    frame_duration = proxy.frame_duration
    duration_delta = Fraction(0)
    if original.duration is not None and proxy.duration is not None:
        duration_delta = proxy.duration - original.duration
        tolerance = frame_duration if frame_duration is not None else Fraction(0)
        if abs(duration_delta) > tolerance:
            mismatches.append("duration")
    elif original.duration is not None and proxy.duration is None:
        mismatches.append("duration_unknown")
    if (
        original.frame_count is not None
        and proxy.frame_count is not None
        and abs(original.frame_count - proxy.frame_count)
        > PROXY_FRAME_COUNT_TOLERANCE
    ):
        mismatches.append("frame_count")
    shift = proxy.presentation_start - original.presentation_start
    if shift not in (Fraction(0), -original.presentation_start):
        # A proxy either preserves the original presentation start or rebases
        # it to the asset origin; any other shift is not a provable mapping.
        mismatches.append("presentation_start")
    return ProxyEquivalence(
        compatible=not mismatches,
        mismatches=tuple(mismatches),
        presentation_start_shift=shift,
        duration_delta=duration_delta,
    )


@dataclass(frozen=True, slots=True)
class ProxyMetadata:
    """Everything a runtime consumer must know about one published proxy."""

    original_path: Path
    media_revision: str
    spec: ProxySpec
    generator_version: int
    facts: ProxyMediaFacts
    original_facts: ProxyMediaFacts
    byte_size: int
    payload_checksum: str
    metadata_checksum: str
    frame_count: int | None = None
    presentation_start_shift: Fraction = Fraction(0)

    def __post_init__(self) -> None:
        object.__setattr__(self, "original_path", Path(self.original_path))
        if not isinstance(self.media_revision, str) or not self.media_revision:
            raise ValueError("media_revision must be a non-empty string")
        if not isinstance(self.spec, ProxySpec):
            raise TypeError("spec must be a ProxySpec")
        if self.generator_version != self.spec.generator_version:
            raise ValueError(
                "generator_version must equal the spec generator version"
            )
        if not isinstance(self.facts, ProxyMediaFacts):
            raise TypeError("facts must be ProxyMediaFacts")
        if not isinstance(self.original_facts, ProxyMediaFacts):
            raise TypeError("original_facts must be ProxyMediaFacts")
        if isinstance(self.byte_size, bool) or self.byte_size < 1:
            raise ValueError("byte_size must be a positive integer")
        for name in ("payload_checksum", "metadata_checksum"):
            value = getattr(self, name)
            if not isinstance(value, str) or len(value) != 64:
                raise ValueError(f"{name} must be a sha256 hex digest")
        if not isinstance(self.presentation_start_shift, Fraction):
            raise TypeError("presentation_start_shift must be a Fraction")

    @property
    def proxy_revision(self) -> str:
        """Stable identity of these proxy bytes plus their verified facts."""

        payload = (
            f"{self.metadata_checksum}|{self.payload_checksum}|"
            f"{self.spec.identity}|{_normalized_path(self.original_path)}|"
            f"{self.media_revision}"
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def payload(self) -> dict[str, object]:
        return {
            "version": PROXY_METADATA_VERSION,
            "original": _normalized_path(self.original_path),
            "media_revision": self.media_revision,
            "spec": _spec_payload(self.spec),
            "generator_version": self.generator_version,
            "facts": self.facts.payload(),
            "original_facts": self.original_facts.payload(),
            "bytes": self.byte_size,
            "frame_count": self.frame_count,
            "presentation_start_shift": _fraction_payload(
                self.presentation_start_shift
            ),
            "payload_sha256": self.payload_checksum,
            "metadata_checksum": self.metadata_checksum,
        }

    @classmethod
    def from_payload(cls, payload: object) -> ProxyMetadata:
        if not isinstance(payload, dict):
            raise ValueError("proxy metadata must be an object")
        try:
            raw_spec = payload["spec"]
            if not isinstance(raw_spec, dict):
                raise ValueError("proxy spec must be an object")
            spec = ProxySpec(
                target_height=int(raw_spec["target_height"]),
                codec=str(raw_spec["codec"]),
                gop_frames=int(raw_spec["gop_frames"]),
                generator_version=int(raw_spec["generator_version"]),
            )
            metadata = cls(
                original_path=Path(str(payload["original"])),
                media_revision=str(payload["media_revision"]),
                spec=spec,
                generator_version=int(payload["generator_version"]),
                facts=ProxyMediaFacts.from_payload(payload["facts"]),
                original_facts=ProxyMediaFacts.from_payload(
                    payload["original_facts"]
                ),
                byte_size=int(payload["bytes"]),
                payload_checksum=str(payload["payload_sha256"]),
                metadata_checksum=str(payload.get("metadata_checksum", "")),
                frame_count=_optional_int(payload.get("frame_count")),
                presentation_start_shift=_fraction_value(
                    payload.get("presentation_start_shift", "0/1")
                ),
            )
        except (KeyError, TypeError) as error:
            raise ValueError("proxy metadata payload is incomplete") from error
        return metadata


@dataclass(frozen=True, slots=True)
class ProxyBinding:
    """One original media revision bound to one exact proxy specification."""

    original_path: Path
    media_revision: str
    spec: ProxySpec

    def __post_init__(self) -> None:
        try:
            path = Path(self.original_path)
        except TypeError as error:
            raise TypeError("original_path must be path-like") from error
        object.__setattr__(self, "original_path", path)
        if not isinstance(self.media_revision, str) or not self.media_revision:
            raise ValueError("media_revision must be a non-empty string")
        if not isinstance(self.spec, ProxySpec):
            raise TypeError("spec must be a ProxySpec")

    @property
    def key(self) -> str:
        payload = (
            f"{_normalized_path(self.original_path)}|{self.media_revision}|"
            f"{self.spec.identity}"
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ProxyRecord:
    """Typed state of one proxy plus the original it belongs to."""

    binding: ProxyBinding
    state: ProxyState
    path: Path | None = None
    failure: str | None = None
    byte_size: int = 0
    metadata: ProxyMetadata | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.binding, ProxyBinding):
            raise TypeError("binding must be a ProxyBinding")
        if not isinstance(self.state, ProxyState):
            raise TypeError("state must be a ProxyState")
        if (self.state is ProxyState.READY) != (self.path is not None):
            raise ValueError("only a ready proxy carries a path")
        if self.state is ProxyState.READY and self.metadata is None:
            raise ValueError("a ready proxy carries its verified metadata")
        if self.state is ProxyState.FAILED and not self.failure:
            raise ValueError("a failed proxy carries a failure code")

    @property
    def usable(self) -> bool:
        return self.state is ProxyState.READY and self.metadata is not None

    @property
    def proxy_revision(self) -> str | None:
        return None if self.metadata is None else self.metadata.proxy_revision


@dataclass(frozen=True, slots=True)
class ProxyGenerationPlan:
    """Everything one generator run needs; no Project state is involved."""

    binding: ProxyBinding
    source_path: Path
    target_path: Path
    metadata_path: Path

    def __post_init__(self) -> None:
        if not isinstance(self.binding, ProxyBinding):
            raise TypeError("binding must be a ProxyBinding")

    @property
    def spec(self) -> ProxySpec:
        return self.binding.spec


@dataclass(frozen=True, slots=True)
class ProxyQuotaSnapshot:
    """Diagnostic view of the proxy cache directory."""

    entries: int
    bytes_used: int
    byte_quota: int


def default_proxy_cache_root() -> Path | None:
    """Per-user derived proxy directory, or ``None`` when unavailable."""

    override = os.environ.get("MOVIX_PROXY_DIR")
    if override:
        return Path(override)
    try:
        home = Path.home()
    except (RuntimeError, KeyError):  # pragma: no cover - defensive
        return None
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        return base / "Movix" / "proxies"
    return home / ".local" / "share" / "movix" / "proxies"


def proxy_spec_for(width: int, height: int) -> ProxySpec | None:
    """The proxy specification for one source raster, or ``None``.

    Only 4K-and-above sources are proxied; everything smaller is decoded
    directly. The trigger is the source raster, never the canvas: a 4K source in
    a 1080p project still pays for a 4K long-GOP seek.
    """

    for name, value in (("width", width), ("height", height)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"{name} must be an integer")
        if value <= 0:
            raise ValueError(f"{name} must be positive")
    if width * height < PROXY_TRIGGER_MIN_PIXELS:
        return None
    # 720p is the first choice; a caller may explicitly ask for the 540p
    # fallback when a 720p encode is rejected, but it never silently downgrades.
    return ProxySpec(PROXY_PRIMARY_HEIGHT)


class ProxyMediaOwner:
    """Runtime owner of proxy bindings, typed state and the on-disk quota."""

    def __init__(
        self,
        directory: Path | None = None,
        *,
        byte_quota: int = DEFAULT_PROXY_QUOTA_BYTES,
        use_default_directory: bool = True,
    ) -> None:
        if directory is None and use_default_directory:
            directory = default_proxy_cache_root()
        if directory is not None and not isinstance(directory, Path):
            raise TypeError("directory must be a Path or None")
        if isinstance(byte_quota, bool) or not isinstance(byte_quota, int):
            raise TypeError("byte_quota must be an integer")
        if byte_quota < 1:
            raise ValueError("byte_quota must be positive")
        self._lock = RLock()
        self._directory = directory
        self._byte_quota = byte_quota
        self._records: dict[str, ProxyRecord] = {}

    @property
    def directory(self) -> Path | None:
        return self._directory

    @property
    def byte_quota(self) -> int:
        return self._byte_quota

    def binding_for(
        self,
        original_path: Path,
        media_revision: str,
        *,
        width: int,
        height: int,
    ) -> ProxyBinding | None:
        """The binding for one source raster, or ``None`` when not proxied."""

        spec = proxy_spec_for(width, height)
        if spec is None:
            return None
        return ProxyBinding(Path(original_path), media_revision, spec)

    def plan(self, binding: ProxyBinding) -> ProxyGenerationPlan | None:
        """The exact paths one generator run must write; ``None`` without a dir."""

        if not isinstance(binding, ProxyBinding):
            raise TypeError("binding must be a ProxyBinding")
        directory = self._directory
        if directory is None:
            return None
        key = binding.key
        return ProxyGenerationPlan(
            binding=binding,
            source_path=binding.original_path,
            target_path=directory / f"{key}{_PROXY_SUFFIX}",
            metadata_path=directory / f"{key}{_METADATA_SUFFIX}",
        )

    def record(self, binding: ProxyBinding) -> ProxyRecord:
        """Current typed state of one binding (reads the derived metadata)."""

        if not isinstance(binding, ProxyBinding):
            raise TypeError("binding must be a ProxyBinding")
        key = binding.key
        with self._lock:
            cached = self._records.get(key)
        if cached is not None and cached.state in (
            ProxyState.GENERATING,
            ProxyState.FAILED,
        ):
            return cached
        discovered = self._read_state(binding)
        with self._lock:
            self._records[key] = discovered
            return discovered

    def mark_generating(self, binding: ProxyBinding) -> ProxyRecord:
        record = ProxyRecord(binding, ProxyState.GENERATING)
        with self._lock:
            self._records[binding.key] = record
        return record

    def mark_ready(
        self,
        binding: ProxyBinding,
        path: Path,
        *,
        byte_size: int | None = None,
    ) -> ProxyRecord:
        """Publish one generated proxy (its metadata is already on disk)."""

        plan = self.plan(binding)
        if plan is None:
            raise ValueError("a proxy owner without a directory cannot be ready")
        metadata = read_proxy_metadata(plan)
        if metadata is None:
            raise ValueError("a ready proxy requires published metadata")
        size = plan.target_path.stat().st_size
        if byte_size is not None and byte_size != size:
            raise ValueError("byte size does not match the published payload")
        record = ProxyRecord(
            binding,
            ProxyState.READY,
            Path(path),
            byte_size=size,
            metadata=metadata,
        )
        with self._lock:
            self._records[binding.key] = record
        return record

    def mark_failed(self, binding: ProxyBinding, failure: str) -> ProxyRecord:
        if not isinstance(failure, str) or not failure:
            raise ValueError("failure must be a non-empty string")
        record = ProxyRecord(binding, ProxyState.FAILED, failure=failure)
        with self._lock:
            self._records[binding.key] = record
        return record

    def invalidate(self, original_path: Path) -> tuple[ProxyBinding, ...]:
        """Drop every proxy of one original (a revision change or removal).

        Only proxies of that exact original are removed; another file's derived
        media is never touched. Returns the bindings that were invalidated.
        """

        normalized = _normalized_path(Path(original_path))
        dropped: list[ProxyBinding] = []
        with self._lock:
            for key, record in tuple(self._records.items()):
                if _normalized_path(record.binding.original_path) != normalized:
                    continue
                del self._records[key]
                dropped.append(record.binding)
        for binding in dropped:
            self._delete_files(binding)
        return tuple(dropped)

    def resolve(self, binding: ProxyBinding) -> Path | None:
        """The usable proxy path, or ``None`` (never the original)."""

        record = self.record(binding)
        return record.path if record.usable else None

    def snapshot(self) -> ProxyQuotaSnapshot:
        entries = 0
        total = 0
        if self._directory is not None:
            for path in self._iter_payloads():
                try:
                    total += path.stat().st_size
                except OSError:
                    continue
                entries += 1
        return ProxyQuotaSnapshot(entries, total, self._byte_quota)

    def enforce_quota(self) -> int:
        """Evict least-recently-used proxies until the byte quota holds.

        Returns the number of evicted payloads. Best effort: an unavailable
        directory is not an error, because the proxy cache is optional.
        """

        directory = self._directory
        if directory is None:
            return 0
        files: list[tuple[float, int, Path]] = []
        total = 0
        for path in self._iter_payloads():
            try:
                stat_result = path.stat()
            except OSError:
                continue
            files.append((stat_result.st_mtime, stat_result.st_size, path))
            total += stat_result.st_size
        if total <= self._byte_quota:
            return 0
        files.sort(key=lambda item: item[0])
        evicted = 0
        with self._lock:
            keys = dict(self._records)
        for _mtime, size, path in files:
            if total <= self._byte_quota:
                break
            if self._discard(path):
                metadata = path.with_name(
                    path.name.replace(_PROXY_SUFFIX, _METADATA_SUFFIX)
                )
                self._discard(metadata)
                total -= size
                evicted += 1
                for key, record in tuple(keys.items()):
                    if record.path == path:
                        with self._lock:
                            self._records.pop(key, None)
        return evicted

    def close(self) -> None:
        with self._lock:
            self._records.clear()

    def _read_state(self, binding: ProxyBinding) -> ProxyRecord:
        plan = self.plan(binding)
        if plan is None:
            return ProxyRecord(binding, ProxyState.UNAVAILABLE)
        try:
            with plan.metadata_path.open("rb") as handle:
                raw = handle.read()
        except OSError:
            return ProxyRecord(binding, ProxyState.UNAVAILABLE)
        try:
            document = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            return ProxyRecord(binding, ProxyState.STALE)
        if not isinstance(document, dict):
            return ProxyRecord(binding, ProxyState.STALE)
        declared = document.get("metadata_checksum")
        if declared is not None and declared != _metadata_checksum(document):
            return ProxyRecord(binding, ProxyState.STALE)
        try:
            metadata = ProxyMetadata.from_payload(document)
        except ValueError:
            return ProxyRecord(binding, ProxyState.STALE)
        if metadata.metadata_checksum != _metadata_checksum(document):
            return ProxyRecord(binding, ProxyState.STALE)
        valid = (
            document.get("version") == PROXY_METADATA_VERSION
            and _normalized_path(metadata.original_path)
            == _normalized_path(binding.original_path)
            and metadata.media_revision == binding.media_revision
            and metadata.spec == binding.spec
        )
        if not valid:
            return ProxyRecord(binding, ProxyState.STALE)
        try:
            size = plan.target_path.stat().st_size
        except OSError:
            return ProxyRecord(binding, ProxyState.STALE)
        if size < 1 or size != metadata.byte_size:
            return ProxyRecord(binding, ProxyState.STALE)
        return ProxyRecord(
            binding,
            ProxyState.READY,
            plan.target_path,
            byte_size=size,
            metadata=metadata,
        )

    def _delete_files(self, binding: ProxyBinding) -> None:
        plan = self.plan(binding)
        if plan is None:
            return
        self._discard(plan.target_path)
        self._discard(plan.metadata_path)

    def _iter_payloads(self):
        directory = self._directory
        if directory is None:
            return
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if entry.name.endswith(_PROXY_SUFFIX) and entry.is_file():
                        yield Path(entry.path)
        except OSError:
            return

    @staticmethod
    def _discard(path: Path) -> bool:
        try:
            path.unlink()
            return True
        except OSError:
            return False


def read_proxy_metadata(plan: ProxyGenerationPlan) -> ProxyMetadata | None:
    """Read and checksum-validate one published metadata document."""

    if not isinstance(plan, ProxyGenerationPlan):
        raise TypeError("plan must be a ProxyGenerationPlan")
    binding = plan.binding
    try:
        raw = plan.metadata_path.read_bytes()
    except OSError:
        return None
    try:
        document = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(document, dict):
        return None
    if document.get("version") != PROXY_METADATA_VERSION:
        return None
    try:
        metadata = ProxyMetadata.from_payload(document)
    except ValueError:
        return None
    if metadata.metadata_checksum != _metadata_checksum(document):
        return None
    if _normalized_path(metadata.original_path) != _normalized_path(
        binding.original_path
    ):
        return None
    if metadata.media_revision != binding.media_revision:
        return None
    if metadata.spec != binding.spec:
        return None
    return metadata


def build_proxy_metadata(
    plan: ProxyGenerationPlan,
    *,
    facts: ProxyMediaFacts,
    original_facts: ProxyMediaFacts,
    byte_size: int,
    payload_checksum: str,
    frame_count: int | None = None,
    presentation_start_shift: Fraction | None = None,
) -> ProxyMetadata:
    """Build the exact metadata document of one verified proxy."""

    if not isinstance(plan, ProxyGenerationPlan):
        raise TypeError("plan must be a ProxyGenerationPlan")
    if not isinstance(facts, ProxyMediaFacts):
        raise TypeError("facts must be ProxyMediaFacts")
    if not isinstance(original_facts, ProxyMediaFacts):
        raise TypeError("original_facts must be ProxyMediaFacts")
    shift = (
        facts.presentation_start - original_facts.presentation_start
        if presentation_start_shift is None
        else Fraction(presentation_start_shift)
    )
    provisional = ProxyMetadata(
        original_path=plan.binding.original_path,
        media_revision=plan.binding.media_revision,
        spec=plan.spec,
        generator_version=plan.spec.generator_version,
        facts=facts,
        original_facts=original_facts,
        byte_size=byte_size,
        payload_checksum=payload_checksum,
        metadata_checksum="0" * 64,
        frame_count=frame_count,
        presentation_start_shift=shift,
    )
    document = provisional.payload()
    checksum = _metadata_checksum(document)
    return ProxyMetadata(
        original_path=provisional.original_path,
        media_revision=provisional.media_revision,
        spec=provisional.spec,
        generator_version=provisional.generator_version,
        facts=provisional.facts,
        original_facts=provisional.original_facts,
        byte_size=provisional.byte_size,
        payload_checksum=provisional.payload_checksum,
        metadata_checksum=checksum,
        frame_count=provisional.frame_count,
        presentation_start_shift=provisional.presentation_start_shift,
    )


def publish_proxy_metadata(
    plan: ProxyGenerationPlan,
    metadata: ProxyMetadata | None = None,
    *,
    byte_size: int | None = None,
    facts: ProxyMediaFacts | None = None,
    original_facts: ProxyMediaFacts | None = None,
    payload_checksum: str | None = None,
    frame_count: int | None = None,
) -> ProxyMetadata:
    """Atomically publish the metadata of one completed proxy.

    The metadata is written after the payload exists and before the owner may
    report ``READY``, so a reader never sees a usable proxy without its exact
    source revision, verified facts and generator version.
    """

    if not isinstance(plan, ProxyGenerationPlan):
        raise TypeError("plan must be a ProxyGenerationPlan")
    if metadata is None:
        if facts is None or original_facts is None:
            raise ValueError(
                "publishing proxy metadata requires verified facts"
            )
        if byte_size is None:
            byte_size = plan.target_path.stat().st_size
        if payload_checksum is None:
            payload_checksum = sha256_file(plan.target_path)
        metadata = build_proxy_metadata(
            plan,
            facts=facts,
            original_facts=original_facts,
            byte_size=int(byte_size),
            payload_checksum=payload_checksum,
            frame_count=frame_count,
        )
    if not isinstance(metadata, ProxyMetadata):
        raise TypeError("metadata must be a ProxyMetadata")
    document = metadata.payload()
    directory = plan.metadata_path.parent
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / f".{plan.metadata_path.stem}.{uuid4().hex}.tmp"
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(document, sort_keys=True))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, plan.metadata_path)
    except OSError:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    return metadata


def sha256_file(path: Path, *, chunk_size: int = 1 << 20) -> str:
    """Content identity of one file (streaming, bounded memory)."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def generate_proxy_media(
    plan: ProxyGenerationPlan,
    *,
    cancel_event: Event | None = None,
    progress: Callable[[str], None] | None = None,
    original_facts: ProxyMediaFacts | None = None,
) -> Path:
    """Encode one proxy, prove it equivalent and publish it atomically.

    The function is blocking by design: the caller owns the worker thread and
    the cancellation event, and must never call it on a UI thread.

    Publish order is fixed and observable:

    1. encode into a temporary file;
    2. close (flush) the temporary file;
    3. probe the temporary proxy again, with a complete cadence scan;
    4. build the temporary metadata document;
    5. prove the metadata matches the probe *and* the original media facts;
    6. ``os.replace`` the payload, then atomically publish the metadata.

    Only after that may the caller record ``READY``. Any failure removes the
    incomplete temporary payload and raises a typed
    :class:`ProxyGenerationError`; the original media stays the decode source
    and no partially written proxy is ever visible.
    """

    if not isinstance(plan, ProxyGenerationPlan):
        raise TypeError("plan must be a ProxyGenerationPlan")
    try:
        import av
    except ModuleNotFoundError as error:  # pragma: no cover - optional
        raise ProxyGenerationError(
            "proxy_generation_unavailable",
            "PyAV is required to generate proxy media",
        ) from error

    def cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    plan.target_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = plan.target_path.with_name(
        f".{plan.target_path.stem}.{uuid4().hex}{_TEMPORARY_SUFFIX}.mp4"
    )
    source = av.open(str(plan.source_path))
    output = None
    written = 0
    published = False
    try:
        video = next(
            (stream for stream in source.streams if stream.type == "video"),
            None,
        )
        if video is None:
            raise ProxyGenerationError(
                PROXY_GENERATION_ENCODE_FAILED,
                "source has no video stream to proxy",
            )
        source_width = int(video.codec_context.width)
        source_height = int(video.codec_context.height)
        if source_height <= plan.spec.target_height:
            target_height = source_height
            target_width = source_width
        else:
            target_height = plan.spec.target_height
            target_width = max(
                2,
                round(source_width * target_height / source_height),
            )
            target_width -= target_width % 2
        rate = video.average_rate or video.guessed_rate
        frame_rate = int(rate) if rate else 25

        output = av.open(
            str(temporary),
            mode="w",
            format="mp4",
            options={"movflags": "+faststart"},
        )
        out_stream = output.add_stream(plan.spec.codec, rate=frame_rate)
        out_stream.width = target_width
        out_stream.height = target_height
        out_stream.pix_fmt = "yuv420p"
        out_stream.options = {
            "g": str(plan.spec.gop_frames),
            "keyint_min": str(plan.spec.gop_frames),
            "sc_threshold": "0",
            "preset": "veryfast",
            "crf": "23",
        }
        for frame in source.decode(video):
            if cancelled():
                raise ProxyGenerationError(PROXY_GENERATION_CANCELLED)
            converted = frame.reformat(
                width=target_width,
                height=target_height,
                format="yuv420p",
            )
            converted.pts = frame.pts
            converted.time_base = frame.time_base
            for packet in out_stream.encode(converted):
                output.mux(packet)
            written += 1
            if progress is not None and written % 120 == 0:
                progress("encoding")
        for packet in out_stream.encode(None):
            output.mux(packet)
        output.close()
        output = None
        if cancelled():
            raise ProxyGenerationError(PROXY_GENERATION_CANCELLED)
    except ProxyGenerationError:
        _close_output(output)
        _discard_path(temporary)
        raise
    except BaseException as error:
        _close_output(output)
        _discard_path(temporary)
        raise ProxyGenerationError(
            PROXY_GENERATION_ENCODE_FAILED,
            str(error),
        ) from error
    finally:
        source.close()
    try:
        if cancelled():
            raise ProxyGenerationError(PROXY_GENERATION_CANCELLED)
        # Step 3: the proxy file itself is probed again, with complete cadence
        # evidence, before any metadata can describe it.
        proxy_probe = probe_local_media(
            temporary,
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
            cancel_event=cancel_event,
        )
        proxy_facts = proxy_facts_from_probe(
            proxy_probe,
            frame_count=written,
        )
        if original_facts is None:
            original_probe = probe_local_media(
                plan.source_path,
                cadence_probe_mode=CadenceProbeMode.NONE,
                cancel_event=cancel_event,
            )
            original_facts = proxy_facts_from_probe(original_probe)
        equivalence = compare_proxy_facts(original_facts, proxy_facts)
        if not equivalence.compatible:
            raise ProxyGenerationError(
                PROXY_GENERATION_NOT_EQUIVALENT,
                ",".join(equivalence.mismatches),
            )
        payload_checksum = sha256_file(temporary)
        byte_size = temporary.stat().st_size
        # Step 4 and 5: build the metadata, then prove it re-parses to exactly
        # the same verified facts it was built from.
        metadata = build_proxy_metadata(
            plan,
            facts=proxy_facts,
            original_facts=original_facts,
            byte_size=byte_size,
            payload_checksum=payload_checksum,
            frame_count=written,
            presentation_start_shift=equivalence.presentation_start_shift,
        )
        reread = ProxyMetadata.from_payload(metadata.payload())
        if reread.facts != metadata.facts or reread.spec != metadata.spec:
            raise ProxyGenerationError(
                PROXY_GENERATION_NOT_EQUIVALENT,
                "metadata does not round-trip",
            )
        # Step 6: publish the payload, then the metadata, each atomically.
        os.replace(temporary, plan.target_path)
        published = True
        publish_proxy_metadata(plan, metadata)
    except ProxyGenerationError:
        _discard_path(temporary)
        if published:
            _discard_path(plan.target_path)
        raise
    except BaseException as error:
        _discard_path(temporary)
        if published:
            _discard_path(plan.target_path)
        code = (
            PROXY_GENERATION_CANCELLED
            if cancelled()
            else PROXY_GENERATION_PROBE_FAILED
        )
        raise ProxyGenerationError(code, str(error)) from error
    return plan.target_path


def _close_output(output: object) -> None:
    if output is None:
        return
    try:
        output.close()
    except Exception:  # pragma: no cover - defensive
        pass


def _discard_path(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _spec_payload(spec: ProxySpec) -> dict[str, object]:
    return {
        "codec": spec.codec,
        "target_height": spec.target_height,
        "gop_frames": spec.gop_frames,
        "generator_version": spec.generator_version,
    }


def _display_transform_token(transform: object) -> str:
    rotation = int(getattr(transform, "rotation_degrees_cw", 0))
    mirrored = bool(getattr(transform, "mirrored_horizontally", False))
    suffix = "-mirror" if mirrored else ""
    return f"rotate-{rotation}{suffix}"


def _metadata_checksum(document: dict[str, object]) -> str:
    body = {
        key: value
        for key, value in document.items()
        if key != "metadata_checksum"
    }
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _fraction_payload(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


def _optional_fraction_payload(value: Fraction | None) -> str | None:
    return None if value is None else _fraction_payload(value)


def _fraction_value(value: object) -> Fraction:
    if isinstance(value, Fraction):
        return value
    if not isinstance(value, str) or "/" not in value:
        raise ValueError("a fraction must be written as 'numerator/denominator'")
    numerator, _, denominator = value.partition("/")
    return Fraction(int(numerator), int(denominator))


def _optional_fraction_value(value: object) -> Fraction | None:
    return None if value is None else _fraction_value(value)


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    return int(value)  # type: ignore[arg-type]


def _optional_str(value: object) -> str | None:
    return None if value is None else str(value)


def _normalized_path(path: Path) -> str:
    try:
        return str(path.resolve(strict=False)).replace("\\", "/").lower()
    except OSError:  # pragma: no cover - defensive
        return str(path).replace("\\", "/").lower()


__all__ = [
    "DEFAULT_PROXY_QUOTA_BYTES",
    "PROXY_FRAME_COUNT_TOLERANCE",
    "PROXY_GENERATOR_VERSION",
    "PROXY_GENERATION_CANCELLED",
    "PROXY_GENERATION_ENCODE_FAILED",
    "PROXY_GENERATION_NOT_EQUIVALENT",
    "PROXY_GENERATION_PROBE_FAILED",
    "PROXY_MAX_GOP_FRAMES",
    "PROXY_METADATA_VERSION",
    "PROXY_TRIGGER_MIN_PIXELS",
    "ProxyBinding",
    "ProxyEquivalence",
    "ProxyGenerationError",
    "ProxyGenerationPlan",
    "ProxyMediaFacts",
    "ProxyMediaOwner",
    "ProxyMetadata",
    "ProxyQuotaSnapshot",
    "ProxyRecord",
    "ProxySpec",
    "ProxyState",
    "build_proxy_metadata",
    "compare_proxy_facts",
    "default_proxy_cache_root",
    "generate_proxy_media",
    "proxy_facts_from_probe",
    "proxy_spec_for",
    "publish_proxy_metadata",
    "read_proxy_metadata",
    "sha256_file",
]
