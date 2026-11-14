"""Bounded on-disk cache of verified physical media observations.

Owner: ``movix.media``. This is a private detail of
:mod:`movix.media.observation_owner`: it persists the *backend-free* evidence
an observation already produced (the same ``AssetObservedMedia`` value the
in-memory retained cache keeps), so reopening a Project in a fresh process does
not have to re-run a whole-file verification scan for a file that is still the
same physical file.

Trust boundary (identical to the in-memory retained cache, never weaker):

* the record is only a *candidate*. ``MediaObservationOwner`` re-stats the file
  and re-proves the exact revision signature (file identity, size, mtime) before
  a consumer can see it; any difference is a miss and a fresh physical scan;
* a persisted Project validation state is never treated as proof. Nothing here
  reads or writes Project, history, dirty or revision state;
* every record carries its own format token, its cache key and the SHA-256 of
  its payload, so a truncated, foreign or corrupted file is a miss rather than
  wrong evidence;
* publication is ``temp file + os.replace`` inside the cache directory, and the
  entry/byte budget is enforced by oldest-entry eviction;
* the whole directory is a derived, deletable resource: removing it only costs
  a re-scan. Every failure is reported as a miss and never raises into the
  observation path.

All methods perform file I/O, so callers must only invoke them from the
observation owner's bounded worker thread.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

# The expected-baseline document shape is owned by Core's Project codec. This
# cache reuses that one codec (like ``movix.media.importing`` already reuses
# ``movix.core._project``) instead of re-declaring the same stream-signature
# schema in a second place that could drift from the Project format.
from movix.core._expected_media_baseline_codec import (
    decode_expected_media_baseline,
    encode_expected_media_baseline,
)

from ._expected_media_observation import (
    AssetObservedMedia,
    MediaLocationObservation,
    MediaUriKind,
    ObservedVideoStreamColor,
    ObservedVideoStreamDecodeFacts,
)
from .color import ColorFieldState, ColorRange, VideoColorFacts

if TYPE_CHECKING:  # pragma: no cover - import cycle avoided at runtime
    from .observation_owner import MediaObservationWorkKey

__all__: list[str] = []

# Exact record identity. Bump this token whenever the *meaning* of the stored
# evidence changes (a new observation fact, a different cadence classification,
# a different revision model): every older record then becomes a miss instead of
# silently answering with evidence produced by other rules.
_FORMAT_TOKEN = "movix.media.observation-cache.v1"
_SUFFIX = ".observation.json"
_TEMPORARY_SUFFIX = ".tmp"
_STALE_TEMPORARY_SECONDS = 3_600
_DEFAULT_MAX_ENTRIES = 512
_DEFAULT_MAX_BYTES = 16 * 1024 * 1024
# One observation is a few kilobytes of JSON. Anything larger is not a record
# this module wrote, so it is a miss instead of an unbounded read.
_MAX_RECORD_BYTES = 1024 * 1024


def default_media_observation_cache_root() -> Path | None:
    """Return the per-user observation cache directory for this platform.

    ``MOVIX_MEDIA_OBSERVATION_CACHE_DIR`` overrides it (tests, packaging
    harnesses and users clearing the cache); an unavailable home directory
    disables the cache instead of writing somewhere unexpected.
    """

    override = os.environ.get("MOVIX_MEDIA_OBSERVATION_CACHE_DIR")
    if override:
        return Path(override)
    try:
        home = Path.home()
    except (RuntimeError, KeyError):  # pragma: no cover - defensive
        return None
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        return base / "Movix" / "observations"
    return home / ".local" / "share" / "movix" / "observations"


def observation_cache_key(key: "MediaObservationWorkKey") -> str:
    """Return the stable file-name identity of one physical work key."""

    target = key.target
    material = "\u0000".join(
        (
            _FORMAT_TOKEN,
            target.normalized_absolute_path,
            target.path_flavor.value,
            "" if key.resolved_location_key is None else key.resolved_location_key,
            key.cadence_probe_mode.value,
        )
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class MediaObservationDiskCache:
    """Bounded, content-verified store of one observation per physical key."""

    def __init__(
        self,
        directory: Path,
        *,
        max_entries: int = _DEFAULT_MAX_ENTRIES,
        max_bytes: int = _DEFAULT_MAX_BYTES,
    ) -> None:
        if not isinstance(directory, Path):
            raise TypeError("directory must be a Path")
        for name, value in (("max_entries", max_entries), ("max_bytes", max_bytes)):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be positive")
        self._directory = directory
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._initialized = False

    @property
    def directory(self) -> Path:
        return self._directory

    @property
    def max_entries(self) -> int:
        return self._max_entries

    @property
    def max_bytes(self) -> int:
        return self._max_bytes

    def load(self, key: "MediaObservationWorkKey") -> AssetObservedMedia | None:
        """Return the stored observation candidate for ``key``, or ``None``.

        The caller still proves the current file revision; this method only
        rejects records it cannot decode or verify.
        """

        path = self._path_for(observation_cache_key(key))
        try:
            with path.open("rb") as handle:
                raw = handle.read(_MAX_RECORD_BYTES + 1)
        except FileNotFoundError:
            return None
        except OSError:
            return None
        if len(raw) > _MAX_RECORD_BYTES:
            _discard(path)
            return None
        try:
            document = json.loads(raw.decode("utf-8"))
            record = _closed_mapping(
                document,
                "",
                ("format", "key", "digest", "payload"),
            )
            if _string(record["format"], "format") != _FORMAT_TOKEN:
                raise ValueError("foreign observation cache format")
            if _string(record["key"], "key") != observation_cache_key(key):
                raise ValueError("observation cache key mismatch")
            payload = _string(record["payload"], "payload")
            if (
                _string(record["digest"], "digest")
                != hashlib.sha256(payload.encode("utf-8")).hexdigest()
            ):
                raise ValueError("observation cache payload digest mismatch")
            return _decode_observed_media(json.loads(payload))
        except (OSError, ValueError, TypeError, KeyError):
            # A record this module cannot fully verify is removed so the same
            # failure cannot repeat on every open.
            _discard(path)
            return None

    def store(
        self,
        key: "MediaObservationWorkKey",
        observation: AssetObservedMedia,
    ) -> bool:
        """Publish one observation atomically; ``False`` means "not cached"."""

        if not isinstance(observation, AssetObservedMedia):
            raise TypeError("observation must be an AssetObservedMedia")
        try:
            payload = json.dumps(
                _encode_observed_media(observation),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        except (TypeError, ValueError):
            return False
        document = json.dumps(
            {
                "format": _FORMAT_TOKEN,
                "key": observation_cache_key(key),
                "digest": hashlib.sha256(payload.encode("utf-8")).hexdigest(),
                "payload": payload,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        path = self._path_for(observation_cache_key(key))
        temporary = self._directory / f".{path.stem}.{uuid4().hex}{_TEMPORARY_SUFFIX}"
        try:
            if not self._initialized:
                self._directory.mkdir(parents=True, exist_ok=True)
                self._initialized = True
            with temporary.open("wb") as handle:
                handle.write(document.encode("utf-8"))
            os.replace(temporary, path)
        except OSError:
            try:
                temporary.unlink()
            except OSError:
                pass
            return False
        try:
            self._evict()
        except OSError:
            # Eviction is best effort; a bounded read still verifies identity.
            return True
        return True

    def discard(self, key: "MediaObservationWorkKey") -> bool:
        """Delete the stored record for ``key``; ``False`` means "not present"."""

        return _discard(self._path_for(observation_cache_key(key)))

    def usage(self) -> tuple[int, int]:
        """Return ``(entry_count, byte_count)`` by scanning the directory."""
        entries = 0
        total = 0
        for path in self._iter_records():
            try:
                total += path.stat().st_size
                entries += 1
            except OSError:
                continue
        return entries, total

    def clear(self) -> None:
        """Delete every cached record (keeps the directory itself)."""

        for path in tuple(self._iter_records()):
            _discard(path)
        for path in tuple(self._iter_temporaries()):
            _discard(path)

    def _path_for(self, key_digest: str) -> Path:
        return self._directory / f"{key_digest}{_SUFFIX}"

    def _iter_records(self):
        try:
            with os.scandir(self._directory) as entries:
                for entry in entries:
                    if entry.name.endswith(_SUFFIX) and entry.is_file():
                        yield Path(entry.path)
        except OSError:
            return

    def _iter_temporaries(self):
        try:
            with os.scandir(self._directory) as entries:
                for entry in entries:
                    if entry.name.endswith(_TEMPORARY_SUFFIX) and entry.is_file():
                        yield Path(entry.path)
        except OSError:
            return

    def _evict(self) -> None:
        deadline = time.time() - _STALE_TEMPORARY_SECONDS
        for path in tuple(self._iter_temporaries()):
            try:
                if path.stat().st_mtime > deadline:
                    continue
            except OSError:
                continue
            _discard(path)
        records: list[tuple[float, int, Path]] = []
        total = 0
        for path in self._iter_records():
            try:
                stat_result = path.stat()
            except OSError:
                continue
            records.append((stat_result.st_mtime, stat_result.st_size, path))
            total += stat_result.st_size
        if total <= self._max_bytes and len(records) <= self._max_entries:
            return
        records.sort(key=lambda item: item[0])
        remaining = len(records)
        for _mtime, size, path in records:
            if total <= self._max_bytes and remaining <= self._max_entries:
                break
            if _discard(path):
                total -= size
                remaining -= 1


def _discard(path: Path) -> bool:
    try:
        path.unlink()
        return True
    except OSError:
        return False


def _encode_observed_media(observation: AssetObservedMedia) -> dict[str, Any]:
    location = observation.location
    return {
        "asset_id": observation.asset_id,
        "location": {
            "requested_uri": location.requested_uri,
            "uri_kind": location.uri_kind.value,
            "resolved_location_key": location.resolved_location_key,
        },
        "revision_signature": encode_expected_media_baseline(
            observation.revision_signature
        ),
        "video_color": [
            {
                "container_stream_index": item.container_stream_index,
                "format_stream_id": item.format_stream_id,
                "facts": _encode_color_facts(item.facts),
            }
            for item in observation.video_color
        ],
        "video_decode_facts": [
            {
                "container_stream_index": item.container_stream_index,
                "format_stream_id": item.format_stream_id,
                "codec": item.codec,
                "bit_depth": item.bit_depth,
                "chroma_subsampling": item.chroma_subsampling,
                "declared_frame_rate": _encode_fraction(
                    item.declared_frame_rate
                ),
            }
            for item in observation.video_decode_facts
        ],
    }


def _decode_observed_media(value: object) -> AssetObservedMedia:
    document = _closed_mapping(
        value,
        "",
        (
            "asset_id",
            "location",
            "revision_signature",
            "video_color",
            "video_decode_facts",
        ),
    )
    location = _closed_mapping(
        document["location"],
        "location",
        ("requested_uri", "uri_kind", "resolved_location_key"),
    )
    video_color = _array(document["video_color"], "video_color")
    video_decode_facts = _array(
        document["video_decode_facts"], "video_decode_facts"
    )
    return AssetObservedMedia(
        asset_id=_string(document["asset_id"], "asset_id"),
        location=MediaLocationObservation(
            requested_uri=_string(
                location["requested_uri"], "location.requested_uri"
            ),
            uri_kind=MediaUriKind(
                _string(location["uri_kind"], "location.uri_kind")
            ),
            resolved_location_key=_string(
                location["resolved_location_key"],
                "location.resolved_location_key",
            ),
        ),
        revision_signature=decode_expected_media_baseline(
            document["revision_signature"]
        ),
        video_color=tuple(
            ObservedVideoStreamColor(
                container_stream_index=_integer(
                    item["container_stream_index"],
                    "video_color.container_stream_index",
                ),
                format_stream_id=_optional_integer(
                    item["format_stream_id"],
                    "video_color.format_stream_id",
                ),
                facts=_decode_color_facts(item["facts"]),
            )
            for item in (
                _closed_mapping(
                    entry,
                    f"video_color[{index}]",
                    ("container_stream_index", "format_stream_id", "facts"),
                )
                for index, entry in enumerate(video_color)
            )
        ),
        video_decode_facts=tuple(
            ObservedVideoStreamDecodeFacts(
                container_stream_index=_integer(
                    item["container_stream_index"],
                    "video_decode_facts.container_stream_index",
                ),
                format_stream_id=_optional_integer(
                    item["format_stream_id"],
                    "video_decode_facts.format_stream_id",
                ),
                codec=_optional_string(item["codec"], "codec"),
                bit_depth=_optional_integer(item["bit_depth"], "bit_depth"),
                chroma_subsampling=_optional_string(
                    item["chroma_subsampling"], "chroma_subsampling"
                ),
                declared_frame_rate=_decode_fraction(
                    item["declared_frame_rate"]
                ),
            )
            for item in (
                _closed_mapping(
                    entry,
                    f"video_decode_facts[{index}]",
                    (
                        "container_stream_index",
                        "format_stream_id",
                        "codec",
                        "bit_depth",
                        "chroma_subsampling",
                        "declared_frame_rate",
                    ),
                )
                for index, entry in enumerate(video_decode_facts)
            )
        ),
    )


_COLOR_FACT_FIELDS = (
    "primaries",
    "transfer",
    "matrix",
    "range",
    "primaries_state",
    "transfer_state",
    "matrix_state",
    "range_state",
    "bit_depth",
    "pixel_format",
    "coded_width_pixels",
    "coded_height_pixels",
    "raw_primaries",
    "raw_transfer",
    "raw_matrix",
    "raw_range",
    "media_size_bytes",
    "media_modified_time_ns",
)


def _encode_color_facts(facts: VideoColorFacts) -> dict[str, Any]:
    return {
        "primaries": facts.primaries,
        "transfer": facts.transfer,
        "matrix": facts.matrix,
        "range": None if facts.range is None else facts.range.value,
        "primaries_state": facts.primaries_state.value,
        "transfer_state": facts.transfer_state.value,
        "matrix_state": facts.matrix_state.value,
        "range_state": facts.range_state.value,
        "bit_depth": facts.bit_depth,
        "pixel_format": facts.pixel_format,
        "coded_width_pixels": facts.coded_width_pixels,
        "coded_height_pixels": facts.coded_height_pixels,
        "raw_primaries": facts.raw_primaries,
        "raw_transfer": facts.raw_transfer,
        "raw_matrix": facts.raw_matrix,
        "raw_range": facts.raw_range,
        "media_size_bytes": facts.media_size_bytes,
        "media_modified_time_ns": facts.media_modified_time_ns,
    }


def _decode_color_facts(value: object) -> VideoColorFacts:
    document = _closed_mapping(value, "facts", _COLOR_FACT_FIELDS)
    color_range = document["range"]
    return VideoColorFacts(
        primaries=_optional_string(document["primaries"], "facts.primaries"),
        transfer=_optional_string(document["transfer"], "facts.transfer"),
        matrix=_optional_string(document["matrix"], "facts.matrix"),
        range=(
            None
            if color_range is None
            else ColorRange(_string(color_range, "facts.range"))
        ),
        primaries_state=ColorFieldState(
            _string(document["primaries_state"], "facts.primaries_state")
        ),
        transfer_state=ColorFieldState(
            _string(document["transfer_state"], "facts.transfer_state")
        ),
        matrix_state=ColorFieldState(
            _string(document["matrix_state"], "facts.matrix_state")
        ),
        range_state=ColorFieldState(
            _string(document["range_state"], "facts.range_state")
        ),
        bit_depth=_optional_integer(document["bit_depth"], "facts.bit_depth"),
        pixel_format=_optional_string(
            document["pixel_format"], "facts.pixel_format"
        ),
        coded_width_pixels=_optional_integer(
            document["coded_width_pixels"], "facts.coded_width_pixels"
        ),
        coded_height_pixels=_optional_integer(
            document["coded_height_pixels"], "facts.coded_height_pixels"
        ),
        raw_primaries=_optional_integer(
            document["raw_primaries"], "facts.raw_primaries"
        ),
        raw_transfer=_optional_integer(
            document["raw_transfer"], "facts.raw_transfer"
        ),
        raw_matrix=_optional_integer(document["raw_matrix"], "facts.raw_matrix"),
        raw_range=_optional_integer(document["raw_range"], "facts.raw_range"),
        media_size_bytes=_integer(
            document["media_size_bytes"], "facts.media_size_bytes"
        ),
        media_modified_time_ns=_integer(
            document["media_modified_time_ns"],
            "facts.media_modified_time_ns",
        ),
    )


def _encode_fraction(value: Fraction | None) -> dict[str, int] | None:
    if value is None:
        return None
    return {"numerator": value.numerator, "denominator": value.denominator}


def _decode_fraction(value: object) -> Fraction | None:
    if value is None:
        return None
    document = _closed_mapping(value, "fraction", ("numerator", "denominator"))
    numerator = _integer(document["numerator"], "fraction.numerator")
    denominator = _integer(document["denominator"], "fraction.denominator")
    if denominator <= 0:
        raise ValueError("fraction denominator must be positive")
    return Fraction(numerator, denominator)


def _closed_mapping(
    value: object,
    path: str,
    fields: tuple[str, ...],
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TypeError(f"{path or 'document'} must be an object")
    keys = set(value)
    missing = [field for field in fields if field not in keys]
    if missing:
        raise ValueError(f"{path or 'document'} is missing {missing!r}")
    unexpected = keys - set(fields)
    if unexpected:
        raise ValueError(f"{path or 'document'} has unexpected {sorted(unexpected)!r}")
    return value


def _array(value: object, path: str) -> list[Any]:
    if not isinstance(value, list):
        raise TypeError(f"{path} must be a list")
    return value


def _string(value: object, path: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{path} must be a string")
    return value


def _optional_string(value: object, path: str) -> str | None:
    if value is None:
        return None
    return _string(value, path)


def _integer(value: object, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{path} must be an integer")
    return value


def _optional_integer(value: object, path: str) -> int | None:
    if value is None:
        return None
    return _integer(value, path)
