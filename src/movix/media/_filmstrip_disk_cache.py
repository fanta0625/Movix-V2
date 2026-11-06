"""Bounded on-disk cache of derived Timeline filmstrip pixels.

Owner: ``movix.media``. This module is a private implementation detail of
:mod:`movix.media.timeline_filmstrip`: it stores one RGB24 sample per file,
addressed by the exact sample identity that produced it, so a reopened project
or a reopened tab can restore filmstrip pixels without decoding the container
again.

Boundaries:

* every file is content-addressed by the caller's identity key and carries the
  expected raster size plus the SHA-256 of its own payload, so a truncated,
  overwritten or otherwise corrupted file is a cache miss, never wrong pixels;
* publication is ``temp file + os.replace`` inside the cache directory, so a
  reader never observes a partially written sample and an interrupted write
  leaves only a recoverable ``.tmp`` file behind;
* the cache is a purely derived, deletable resource: it never touches Project,
  history, dirty or revision state, and deleting the directory only costs
  re-decoding;
* the total byte budget is enforced by oldest-file eviction, and the module
  never raises into the decode path: every failure is reported as a miss.

All methods perform file I/O, so callers must only invoke them from the
filmstrip owner's bounded worker (never from the GUI thread).
"""

from __future__ import annotations

import hashlib
import os
import struct
import time
from pathlib import Path
from uuid import uuid4

__all__: list[str] = []


def default_timeline_filmstrip_cache_root() -> Path | None:
    """Return the per-user derived filmstrip cache directory for this platform.

    ``MOVIX_FILMSTRIP_CACHE_DIR`` overrides it (tests, packaging harnesses and
    users clearing the cache); an unavailable home directory disables the cache
    instead of writing somewhere unexpected.
    """

    override = os.environ.get("MOVIX_FILMSTRIP_CACHE_DIR")
    if override:
        return Path(override)
    try:
        home = Path.home()
    except (RuntimeError, KeyError):  # pragma: no cover - defensive
        return None
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        return base / "Movix" / "filmstrip"
    return home / ".local" / "share" / "movix" / "filmstrip"


_MAGIC = b"MOVIXFS2"
# magic, identity key, raster size, payload digest, payload length, and the
# exact presentation time of the frame the pixels actually came from.
_HEADER = struct.Struct("<8s32sII32sIqq")
_SUFFIX = ".fs"
_TEMPORARY_SUFFIX = ".tmp"
# Abandoned temporary files older than this are reclaimed during eviction.
_STALE_TEMPORARY_SECONDS = 3_600
_DEFAULT_MAX_BYTES = 256 * 1024 * 1024


class FilmstripDiskCache:
    """Content-addressed, byte-bounded file store for filmstrip samples."""

    def __init__(
        self,
        directory: Path,
        *,
        max_bytes: int = _DEFAULT_MAX_BYTES,
    ) -> None:
        if not isinstance(directory, Path):
            raise TypeError("directory must be a Path")
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int):
            raise TypeError("max_bytes must be an integer")
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        self._directory = directory
        self._max_bytes = max_bytes
        self._published_bytes = 0
        self._initialized = False

    @property
    def directory(self) -> Path:
        return self._directory

    @property
    def max_bytes(self) -> int:
        return self._max_bytes

    def _path_for(self, key: str) -> Path:
        return self._directory / f"{key}{_SUFFIX}"

    def read(
        self,
        key: str,
        *,
        width: int,
        height: int,
    ) -> tuple[bytes, int, int] | None:
        """Return ``(rgb_bytes, time_value, time_scale)`` for ``key``.

        Any mismatch (missing file, wrong magic, another raster size, another
        payload digest, truncated payload) is treated as a miss and the bogus
        file is removed so the same failure cannot repeat.
        """

        path = self._path_for(key)
        try:
            with path.open("rb") as handle:
                header = handle.read(_HEADER.size)
                if len(header) != _HEADER.size:
                    raise ValueError("short header")
                (
                    magic,
                    stored_key,
                    file_width,
                    file_height,
                    digest,
                    length,
                    time_value,
                    time_scale,
                ) = _HEADER.unpack(header)
                if magic != _MAGIC:
                    raise ValueError("bad magic")
                if stored_key.hex() != key:
                    raise ValueError("identity mismatch")
                if (file_width, file_height) != (width, height):
                    raise ValueError("raster size mismatch")
                expected = width * height * 3
                if length != expected:
                    raise ValueError("payload length mismatch")
                payload = handle.read(expected)
                if len(payload) != expected:
                    raise ValueError("short payload")
                if hashlib.sha256(payload).digest() != digest:
                    raise ValueError("payload digest mismatch")
                if time_scale <= 0 or time_value < 0:
                    raise ValueError("invalid presentation time")
                return payload, time_value, time_scale
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            self._discard(path)
            return None

    def write(
        self,
        key: str,
        *,
        width: int,
        height: int,
        rgb_bytes: bytes,
        time_value: int = 0,
        time_scale: int = 1,
    ) -> bool:
        """Publish one sample atomically; ``False`` means "no cache"."""

        if len(rgb_bytes) != width * height * 3:
            raise ValueError("rgb_bytes must contain exactly RGB24 pixels")
        if time_scale <= 0 or time_value < 0:
            raise ValueError("invalid presentation time")
        path = self._path_for(key)
        temporary = self._directory / f".{key}.{uuid4().hex}{_TEMPORARY_SUFFIX}"
        header = _HEADER.pack(
            _MAGIC,
            bytes.fromhex(key),
            width,
            height,
            hashlib.sha256(rgb_bytes).digest(),
            len(rgb_bytes),
            time_value,
            time_scale,
        )
        try:
            if not self._initialized:
                self._directory.mkdir(parents=True, exist_ok=True)
                self._initialized = True
            with temporary.open("wb") as handle:
                handle.write(header)
                handle.write(rgb_bytes)
            os.replace(temporary, path)
        except OSError:
            try:
                temporary.unlink()
            except OSError:
                pass
            return False
        self._published_bytes += len(rgb_bytes) + _HEADER.size
        try:
            self._evict()
        except OSError:
            # Eviction is best effort: a bounded read still verifies identity,
            # so a cache that temporarily exceeds the budget stays correct.
            return True
        return True

    def usage(self) -> tuple[int, int]:
        """Return ``(entry_count, byte_count)`` by scanning the directory.

        Diagnostic only: this performs file I/O and must never run on the GUI
        thread.
        """

        entries = 0
        total = 0
        for path in self._iter_samples():
            try:
                total += path.stat().st_size
                entries += 1
            except OSError:
                continue
        return entries, total

    def clear(self) -> None:
        """Delete every cached sample (keeps the directory itself)."""

        for path in self._iter_samples():
            self._discard(path)
        for path in self._iter_temporaries():
            self._discard(path)
        self._published_bytes = 0

    def _iter_samples(self):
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
        self._reclaim_temporaries()
        files: list[tuple[float, int, Path]] = []
        total = 0
        for path in self._iter_samples():
            try:
                stat_result = path.stat()
            except OSError:
                continue
            files.append((stat_result.st_mtime, stat_result.st_size, path))
            total += stat_result.st_size
        if total <= self._max_bytes:
            self._published_bytes = total
            return
        files.sort(key=lambda item: item[0])
        for _mtime, size, path in files:
            if total <= self._max_bytes:
                break
            if self._discard(path):
                total -= size
        self._published_bytes = max(0, total)

    def _reclaim_temporaries(self) -> None:
        deadline = time.time() - _STALE_TEMPORARY_SECONDS
        for path in self._iter_temporaries():
            try:
                if path.stat().st_mtime > deadline:
                    continue
            except OSError:
                continue
            self._discard(path)

    @staticmethod
    def _discard(path: Path) -> bool:
        try:
            path.unlink()
            return True
        except OSError:
            return False
