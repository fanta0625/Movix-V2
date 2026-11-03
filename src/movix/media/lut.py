"""Controlled creative 3D LUT resources: parse, identity, library, resolution.

Owner: movix.media. This module owns every physical fact about a creative LUT
file, and nothing about how a Clip uses it:

* the closed ``.cube`` subset the first LUT batch accepts (3D grid only, grid
  edge 2..65, domain exactly 0..1, values inside 0..1);
* the content identity of one LUT - ``sha256:<hex>`` over the exact file bytes
  that were validated when the user applied it;
* the LUT library: the shipped presets plus the per-user directory, indexed by
  content identity, never by name or path;
* resolution of one persistent Core ``ClipCreativeLut`` reference to a parsed
  grid, or to a typed missing/corrupt/unsupported/size-mismatch outcome.

The persistent reference itself is Core truth. A resolution result is a
derived fact recomputed from the library on every consumer admission, so a
deleted, replaced or edited LUT file can never keep feeding stale pixels and a
same-named different file can never stand in for the applied content. That
freshness is enforced by every library query, not only by an explicit refresh.

Nothing here interpolates a colour: the single trilinear kernel lives in the
shared native compositor, which both Program Preview and Export call.
"""

from __future__ import annotations

import hashlib
import os
import struct
import time
from array import array
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from pathlib import Path
from typing import Iterable, Sequence

from movix.core import (
    CLIP_LUT_ID_PREFIX,
    CLIP_LUT_MAX_SIZE,
    CLIP_LUT_MIN_SIZE,
    ClipCreativeLut,
    is_creative_lut_id,
)

__all__ = [
    "CUBE_LUT_MAX_FILE_BYTES",
    "CubeLutDocument",
    "LutGrid",
    "LutLibrary",
    "LutLibraryEntry",
    "LutResolution",
    "LutResolutionState",
    "ResolvedCreativeLut",
    "LutResourceError",
    "builtin_lut_root",
    "default_lut_library",
    "encode_native_lut",
    "lut_content_id",
    "parse_cube_lut",
    "resolve_creative_lut",
]

#: A controlled creative LUT is a small text grid; anything larger is refused
#: instead of being read into memory.
CUBE_LUT_MAX_FILE_BYTES = 8 * 1024 * 1024

_CUBE_SUFFIX = ".cube"
_DOMAIN_IDENTITY = (0.0, 0.0, 0.0)
_DOMAIN_IDENTITY_MAX = (1.0, 1.0, 1.0)


class LutResourceError(Exception):
    """One typed physical LUT resource failure.

    ``code`` is the stable machine token the consumer reports; the message is
    operator-facing detail. Every failure means "this LUT cannot be used", never
    "apply no LUT instead".
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class LutResolutionState(str, Enum):
    """Outcome of resolving one persistent LUT reference against the library.

    Because a reference names exact content, a deleted, replaced, edited or
    corrupt file all mean the same thing at consumption time: the applied
    content is not available. There is deliberately no "a file with this name
    exists" branch, so a same-named different LUT can never stand in.
    """

    RESOLVED = "resolved"
    MISSING = "missing"
    SIZE_MISMATCH = "size_mismatch"


@dataclass(frozen=True, slots=True)
class LutGrid:
    """One parsed, immutable 3D LUT grid.

    ``data`` is tightly packed little-endian ``f32`` RGB triples ordered with
    the red index changing fastest (the ``.cube`` order). ``size`` is the grid
    edge, so ``len(data) == size ** 3 * 3 * 4``. The grid is content-addressed
    by ``lut_id`` and is never re-derived from the reference that names it.
    """

    size: int
    data: bytes
    lut_id: str

    def __post_init__(self) -> None:
        if (
            isinstance(self.size, bool)
            or not isinstance(self.size, int)
            or not CLIP_LUT_MIN_SIZE <= self.size <= CLIP_LUT_MAX_SIZE
        ):
            raise ValueError("LutGrid size is outside the supported range")
        if not isinstance(self.data, bytes):
            raise TypeError("LutGrid data must be bytes")
        if len(self.data) != self.size**3 * 3 * 4:
            raise ValueError("LutGrid data must cover the whole RGB grid")
        if not is_creative_lut_id(self.lut_id):
            raise ValueError("LutGrid lut_id must be a content identity token")

@dataclass(frozen=True, slots=True)
class CubeLutDocument:
    """One validated ``.cube`` document: its optional title and parsed grid."""

    title: str | None
    grid: LutGrid


@dataclass(frozen=True, slots=True)
class LutLibraryEntry:
    """One usable LUT in the library, addressed by content identity."""

    lut_id: str
    name: str
    size: int
    path: Path

    def reference(self, intensity: Fraction = Fraction(1)) -> ClipCreativeLut:
        """Return the persistent Clip reference this entry would apply."""

        return ClipCreativeLut(
            lut_id=self.lut_id,
            name=self.name,
            size=self.size,
            intensity=intensity,
        )


@dataclass(frozen=True, slots=True)
class ResolvedCreativeLut:
    """One verified creative LUT: the persistent reference plus its grid.

    Consumers carry this instead of re-resolving per frame. It is still a
    derived fact: it is built from a fresh library resolution for the exact
    reference the Project records, and it never becomes Project truth.
    """

    reference: ClipCreativeLut
    grid: LutGrid

    def __post_init__(self) -> None:
        if not isinstance(self.reference, ClipCreativeLut):
            raise TypeError("reference must be a ClipCreativeLut")
        if not isinstance(self.grid, LutGrid):
            raise TypeError("grid must be a LutGrid")
        if self.grid.lut_id != self.reference.lut_id:
            raise ValueError("resolved grid must carry the reference identity")
        if self.grid.size != self.reference.size:
            raise ValueError("resolved grid must match the reference grid size")

    @property
    def intensity(self) -> Fraction:
        return self.reference.intensity


@dataclass(frozen=True, slots=True)
class LutResolution:
    """Resolution of one persistent LUT reference.

    ``grid`` is present only when ``state`` is RESOLVED. Every other state is a
    blocking outcome: the consumer must refuse to produce a Program frame or
    start an Export job instead of silently rendering without the LUT.
    """

    state: LutResolutionState
    lut_id: str
    name: str
    size: int
    grid: LutGrid | None = None
    error_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.state, LutResolutionState):
            raise TypeError("state must be a LutResolutionState")
        if not is_creative_lut_id(self.lut_id):
            raise ValueError("lut_id must be a content identity token")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if isinstance(self.size, bool) or not isinstance(self.size, int):
            raise ValueError("size must be an integer")
        if (self.grid is None) is (self.state is LutResolutionState.RESOLVED):
            raise ValueError("only a resolved LUT carries its grid")

    @property
    def is_resolved(self) -> bool:
        """Whether the referenced LUT content is available and verified."""

        return self.state is LutResolutionState.RESOLVED


def lut_content_id(raw: bytes) -> str:
    """Return the content identity token of one LUT file's exact bytes."""

    if not isinstance(raw, bytes):
        raise TypeError("raw must be bytes")
    return CLIP_LUT_ID_PREFIX + hashlib.sha256(raw).hexdigest()


def _parse_error(code: str, message: str) -> LutResourceError:
    return LutResourceError(code, message)


def _require_domain(
    values: Sequence[str],
    *,
    expected: tuple[float, float, float],
    keyword: str,
    line_number: int,
) -> None:
    if len(values) != 3:
        raise _parse_error(
            "lut_corrupt",
            f"line {line_number}: {keyword} requires three numbers",
        )
    parsed: list[float] = []
    for text in values:
        try:
            parsed.append(float(text))
        except ValueError as error:
            raise _parse_error(
                "lut_corrupt",
                f"line {line_number}: {keyword} is not numeric",
            ) from error
    if tuple(parsed) != expected:
        raise _parse_error(
            "lut_unsupported_format",
            f"line {line_number}: {keyword} must be the identity domain",
        )


def _unquote_title(rest: str) -> str | None:
    text = rest.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    return text or None


def parse_cube_lut(raw: bytes, *, lut_id: str | None = None) -> CubeLutDocument:
    """Parse one controlled Adobe ``.cube`` 3D LUT.

    The accepted subset is closed and documented (Color Contract §12):

    * ``.cube`` text, UTF-8 with an optional BOM, ``#`` comments and blank lines;
    * ``TITLE`` (display only, ignored for identity);
    * exactly one ``LUT_3D_SIZE`` between 2 and 65;
    * optional ``DOMAIN_MIN``/``DOMAIN_MAX`` that must be the identity domain;
    * exactly ``size ** 3`` ``r g b`` rows, each value finite and inside
      ``[0, 1]``.

    Anything else - a 1D LUT, a shaper LUT, a non-identity domain, an unknown
    keyword, a wrong row count, a non-numeric or out-of-range value - is a typed
    failure instead of an approximation.
    """

    if not isinstance(raw, bytes):
        raise TypeError("raw must be bytes")
    if len(raw) > CUBE_LUT_MAX_FILE_BYTES:
        raise _parse_error(
            "lut_file_too_large",
            "LUT file is larger than the controlled maximum",
        )
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise _parse_error(
            "lut_corrupt",
            "LUT file is not valid UTF-8 text",
        ) from error

    size: int | None = None
    title: str | None = None
    values: list[float] = []
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        keyword = parts[0]
        upper = keyword.upper()
        if upper == "TITLE":
            if title is not None:
                raise _parse_error(
                    "lut_corrupt",
                    f"line {line_number}: duplicate TITLE",
                )
            title = _unquote_title(line[len(keyword) :])
            continue
        if upper == "LUT_3D_SIZE":
            if size is not None:
                raise _parse_error(
                    "lut_corrupt",
                    f"line {line_number}: duplicate LUT_3D_SIZE",
                )
            if len(parts) != 2:
                raise _parse_error(
                    "lut_corrupt",
                    f"line {line_number}: LUT_3D_SIZE requires one number",
                )
            try:
                declared = int(parts[1])
            except ValueError as error:
                raise _parse_error(
                    "lut_corrupt",
                    f"line {line_number}: LUT_3D_SIZE is not an integer",
                ) from error
            if not CLIP_LUT_MIN_SIZE <= declared <= CLIP_LUT_MAX_SIZE:
                raise _parse_error(
                    "lut_unsupported_format",
                    "LUT_3D_SIZE is outside the supported range",
                )
            size = declared
            continue
        if upper in ("LUT_1D_SIZE", "LUT_1D_INPUT_RANGE"):
            raise _parse_error(
                "lut_unsupported_format",
                "only 3D creative LUTs are supported",
            )
        if upper == "DOMAIN_MIN":
            _require_domain(
                parts[1:],
                expected=_DOMAIN_IDENTITY,
                keyword="DOMAIN_MIN",
                line_number=line_number,
            )
            continue
        if upper == "DOMAIN_MAX":
            _require_domain(
                parts[1:],
                expected=_DOMAIN_IDENTITY_MAX,
                keyword="DOMAIN_MAX",
                line_number=line_number,
            )
            continue
        try:
            row = [float(text_value) for text_value in parts]
        except ValueError as error:
            if upper.startswith("LUT_") or keyword[0].isalpha():
                raise _parse_error(
                    "lut_unsupported_format",
                    f"line {line_number}: unsupported keyword {keyword}",
                ) from error
            raise _parse_error(
                "lut_corrupt",
                f"line {line_number}: grid value is not numeric",
            ) from error
        if size is None:
            raise _parse_error(
                "lut_corrupt",
                f"line {line_number}: grid data precedes LUT_3D_SIZE",
            )
        if len(parts) != 3:
            raise _parse_error(
                "lut_corrupt",
                f"line {line_number}: grid row must contain three numbers",
            )
        for value in row:
            if value != value or value in (float("inf"), float("-inf")):
                raise _parse_error(
                    "lut_corrupt",
                    f"line {line_number}: grid value is not finite",
                )
            if value < 0.0 or value > 1.0:
                raise _parse_error(
                    "lut_corrupt",
                    f"line {line_number}: grid value is outside [0, 1]",
                )
            values.append(value)
    if size is None:
        raise _parse_error(
            "lut_unsupported_format",
            "the file is not a 3D .cube LUT",
        )
    expected_values = size**3 * 3
    if len(values) != expected_values:
        raise _parse_error(
            "lut_corrupt",
            "LUT grid row count does not match LUT_3D_SIZE",
        )
    packed = array("f", values)
    if struct.pack("<f", 1.0) != struct.pack("=f", 1.0):  # pragma: no cover
        packed.byteswap()
    grid = LutGrid(
        size=size,
        data=packed.tobytes(),
        lut_id=lut_id if lut_id is not None else lut_content_id(raw),
    )
    return CubeLutDocument(title=title, grid=grid)


def builtin_lut_root() -> Path:
    """Return the shipped read-only creative LUT preset directory."""

    return Path(__file__).resolve().parent / "luts"


def _default_user_lut_root() -> Path | None:
    """Return the per-user writable LUT directory for this platform.

    ``MOVIX_LUT_DIR`` overrides it (tests and packaging harnesses); an
    unavailable home directory disables the user library instead of writing
    somewhere unexpected.
    """

    override = os.environ.get("MOVIX_LUT_DIR")
    if override:
        return Path(override)
    try:
        home = Path.home()
    except (RuntimeError, KeyError):  # pragma: no cover - defensive
        return None
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        return base / "Movix" / "luts"
    return home / ".local" / "share" / "movix" / "luts"


@dataclass(frozen=True, slots=True)
class _FileFact:
    """Cached parse result of one physical LUT file."""

    size_bytes: int
    modified_time_ns: int
    lut_id: str | None
    name: str
    grid: LutGrid | None
    verified_time_ns: int


# A file-system timestamp is only trusted once it is older than this window.
# Linux file systems stamp writes from the timer tick (4 ms at ``HZ=250``), so a
# same-size in-place rewrite can leave `st_mtime_ns`/`st_ctime_ns` byte-identical,
# and FAT stores 2 s granularity.  A content read that happened at least this
# long ago therefore cannot share a timestamp with a later write, so the stat
# fast path is authoritative; a younger read is re-read instead of answering
# from a possibly stale identity.
_COARSE_TIMESTAMP_WINDOW_NS = 2_000_000_000


def _timestamp_is_authoritative(verified_time_ns: int, *, now_ns: int) -> bool:
    """Whether a cached content read predates any possible same-stamp write."""

    return now_ns - verified_time_ns >= _COARSE_TIMESTAMP_WINDOW_NS


class LutLibrary:
    """Content-addressed creative LUT library over one or two directories.

    The shipped preset directory is read-only; the optional import directory is
    where an explicitly imported LUT is copied under its content identity. An
    entry is addressed by ``lut_id`` only, so a renamed file, a same-named
    different file or a re-ordered directory can never change what an existing
    Project reference resolves to.
    """

    def __init__(
        self,
        roots: Iterable[Path | str],
        *,
        import_root: Path | str | None = None,
    ) -> None:
        scanned = tuple(Path(root) for root in roots)
        self._import_root = None if import_root is None else Path(import_root)
        if self._import_root is not None and self._import_root not in scanned:
            scanned = scanned + (self._import_root,)
        self._roots = scanned
        self._facts: dict[Path, _FileFact] = {}
        self._root_mtimes: dict[Path, int | None] = {}
        self._entries: tuple[LutLibraryEntry, ...] | None = None
        self._by_id: dict[str, LutLibraryEntry] = {}
        self._root_verified_time_ns = time.time_ns()

    @property
    def roots(self) -> tuple[Path, ...]:
        return self._roots

    @property
    def import_root(self) -> Path | None:
        return self._import_root

    def refresh(self) -> None:
        """Drop the cached index so the next query re-reads the directories."""

        self._entries = None
        self._root_mtimes = {}
        self._by_id = {}
        self._facts = {}
        self._root_verified_time_ns = 0

    def entries(self) -> tuple[LutLibraryEntry, ...]:
        """Return every usable LUT, ordered by directory then file name.

        The scan is cached, but the cache is only trusted while the physical
        files and directories behind it are unchanged. A deleted, replaced or
        newly restored LUT file therefore invalidates the index on the next
        query, so a consumer admission never answers from a stale scan.
        """

        if self._entries is None:
            self._entries = self._scan()
        elif not self._index_is_current():
            self.refresh()
            self._entries = self._scan()
        return self._entries

    def entry(self, lut_id: str) -> LutLibraryEntry | None:
        """Return the library entry with this exact content identity."""

        self.entries()
        return self._by_id.get(lut_id)

    def resolve(self, reference: ClipCreativeLut) -> LutResolution:
        """Resolve one persistent Clip reference against the library.

        Only an exact content match is RESOLVED. A missing identity is MISSING
        even when a file with the same display name exists, and a grid whose
        edge disagrees with the recorded claim is SIZE_MISMATCH instead of
        being rendered as a different LUT than the Project records.
        """

        if not isinstance(reference, ClipCreativeLut):
            raise TypeError("reference must be a ClipCreativeLut")
        entry = self.entry(reference.lut_id)
        if entry is None:
            return LutResolution(
                state=LutResolutionState.MISSING,
                lut_id=reference.lut_id,
                name=reference.name,
                size=reference.size,
                error_code="lut_missing",
            )
        fact = self._facts.get(entry.path)
        if fact is None or fact.grid is None:  # pragma: no cover - defensive
            return LutResolution(
                state=LutResolutionState.MISSING,
                lut_id=reference.lut_id,
                name=reference.name,
                size=reference.size,
                error_code="lut_missing",
            )
        if fact.grid.size != reference.size:
            return LutResolution(
                state=LutResolutionState.SIZE_MISMATCH,
                lut_id=reference.lut_id,
                name=reference.name,
                size=reference.size,
                error_code="lut_size_mismatch",
            )
        return LutResolution(
            state=LutResolutionState.RESOLVED,
            lut_id=reference.lut_id,
            name=reference.name,
            size=reference.size,
            grid=fact.grid,
        )

    def grid(self, reference: ClipCreativeLut) -> LutGrid:
        """Return the parsed grid of one reference or raise its typed failure."""

        resolution = self.resolve(reference)
        if resolution.grid is None:
            raise _parse_error(
                resolution.error_code or "lut_missing",
                f"LUT {reference.name!r} cannot be used: {resolution.state.value}",
            )
        return resolution.grid

    def import_file(self, source: Path | str) -> LutLibraryEntry:
        """Validate one LUT file and publish it into the import directory.

        The file is validated and content-addressed before it is written, the
        write is atomic, and an identical file already in the library is
        reused instead of being copied twice. The source file is only read.
        """

        path = Path(source)
        try:
            raw = path.read_bytes()
        except FileNotFoundError as error:
            raise _parse_error(
                "lut_file_missing", f"LUT file does not exist: {path}"
            ) from error
        except OSError as error:
            raise _parse_error(
                "lut_file_unreadable", f"LUT file cannot be read: {path}"
            ) from error
        document = parse_cube_lut(raw)
        if self._import_root is None:
            raise _parse_error(
                "lut_import_unavailable",
                "No writable LUT library directory is available",
            )
        lut_id = document.grid.lut_id
        target = self._import_root / f"{lut_id[len(CLIP_LUT_ID_PREFIX):]}{_CUBE_SUFFIX}"
        try:
            self._import_root.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                temporary = target.with_name(f".{target.name}.tmp")
                temporary.write_bytes(raw)
                os.replace(temporary, target)
        except OSError as error:
            raise _parse_error(
                "lut_import_failed",
                f"LUT file cannot be published into the library: {target}",
            ) from error
        self.refresh()
        entry = self.entry(lut_id)
        if entry is None:  # pragma: no cover - defensive
            raise _parse_error(
                "lut_import_failed",
                "The imported LUT is not readable from the library",
            )
        return entry

    # -- internals --------------------------------------------------------

    def _scan(self) -> tuple[LutLibraryEntry, ...]:
        entries: list[LutLibraryEntry] = []
        by_id: dict[str, LutLibraryEntry] = {}
        seen_paths: set[Path] = set()
        for root in self._roots:
            try:
                candidates = sorted(
                    child
                    for child in root.iterdir()
                    if child.suffix.lower() == _CUBE_SUFFIX and child.is_file()
                )
            except (FileNotFoundError, NotADirectoryError, PermissionError):
                continue
            for candidate in candidates:
                resolved = candidate
                if resolved in seen_paths:
                    continue
                seen_paths.add(resolved)
                fact = self._fact_for(resolved)
                if fact is None or fact.grid is None or fact.lut_id is None:
                    # An unusable file is not offered for browsing; a Project
                    # reference to it still resolves to its typed failure.
                    continue
                if fact.lut_id in by_id:
                    continue
                entry = LutLibraryEntry(
                    lut_id=fact.lut_id,
                    name=fact.name,
                    size=fact.grid.size,
                    path=resolved,
                )
                by_id[fact.lut_id] = entry
                entries.append(entry)
        self._by_id = by_id
        self._root_mtimes = self._current_root_mtimes()
        self._root_verified_time_ns = time.time_ns()
        return tuple(entries)

    def _current_root_mtimes(self) -> dict[Path, int | None]:
        """Read the freshness token of every root directory.

        A directory mtime changes when a file is created, deleted or renamed
        inside it, which is exactly what an unchanged file's own cache entry
        cannot see.
        """

        mtimes: dict[Path, int | None] = {}
        for root in self._roots:
            try:
                mtimes[root] = root.stat().st_mtime_ns
            except OSError:
                mtimes[root] = None
        return mtimes

    def _index_is_current(self) -> bool:
        """Whether the cached index still matches the physical LUT files."""

        now_ns = time.time_ns()
        # A directory stamp has the same coarse granularity as a file stamp, so
        # a create/rename/unlink inside one tick would otherwise be invisible.
        if not _timestamp_is_authoritative(
            self._root_verified_time_ns, now_ns=now_ns
        ):
            return False
        if self._current_root_mtimes() != self._root_mtimes:
            return False
        for path, fact in self._facts.items():
            if not _timestamp_is_authoritative(fact.verified_time_ns, now_ns=now_ns):
                return False
            try:
                stat = path.stat()
            except OSError:
                return False
            if (
                stat.st_size != fact.size_bytes
                or stat.st_mtime_ns != fact.modified_time_ns
            ):
                return False
        return True

    def _fact_for(self, path: Path) -> _FileFact | None:
        try:
            stat = path.stat()
        except OSError:
            self._facts.pop(path, None)
            return None
        cached = self._facts.get(path)
        now_ns = time.time_ns()
        if (
            cached is not None
            and cached.size_bytes == stat.st_size
            and cached.modified_time_ns == stat.st_mtime_ns
            and _timestamp_is_authoritative(cached.verified_time_ns, now_ns=now_ns)
        ):
            return cached
        try:
            raw = path.read_bytes()
        except OSError:
            fact = _FileFact(
                stat.st_size,
                stat.st_mtime_ns,
                None,
                path.stem,
                None,
                now_ns,
            )
            self._facts[path] = fact
            return fact
        lut_id = lut_content_id(raw)
        try:
            document = parse_cube_lut(raw, lut_id=lut_id)
        except LutResourceError:
            fact = _FileFact(
                stat.st_size,
                stat.st_mtime_ns,
                lut_id,
                path.stem,
                None,
                now_ns,
            )
            self._facts[path] = fact
            return fact
        name = document.title or path.stem
        fact = _FileFact(
            stat.st_size,
            stat.st_mtime_ns,
            lut_id,
            name,
            document.grid,
            now_ns,
        )
        self._facts[path] = fact
        return fact


_DEFAULT_LIBRARY: LutLibrary | None = None


def default_lut_library() -> LutLibrary:
    """Return the process-wide creative LUT library.

    The shipped presets are always available; the per-user directory is where
    an explicitly imported LUT is published. Consumers that need isolation
    (tests, batch tools) construct their own ``LutLibrary`` instead.
    """

    global _DEFAULT_LIBRARY
    if _DEFAULT_LIBRARY is None:
        user_root = _default_user_lut_root()
        roots = (
            (builtin_lut_root(),)
            if user_root is None
            else (builtin_lut_root(), user_root)
        )
        _DEFAULT_LIBRARY = LutLibrary(roots, import_root=user_root)
    return _DEFAULT_LIBRARY


def encode_native_lut(
    module: object,
    *,
    size: int,
    intensity: Fraction,
    data: bytes,
):
    """Encode one verified grid plus its exact intensity as a native value.

    A zero intensity is the documented identity, so it is not sent at all: the
    compositor then keeps the byte-exact pre-LUT raster.
    """

    if isinstance(size, bool) or not isinstance(size, int):
        raise TypeError("size must be an integer")
    if not CLIP_LUT_MIN_SIZE <= size <= CLIP_LUT_MAX_SIZE:
        raise ValueError("size must be inside the supported grid range")
    if isinstance(intensity, bool) or not isinstance(intensity, Fraction):
        raise TypeError("intensity must be an exact Fraction")
    if intensity < 0 or intensity > 1:
        raise ValueError("intensity must stay within [0, 1]")
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    if len(data) != size**3 * 3 * 4:
        raise ValueError("data must cover the whole RGB grid")
    if intensity == 0:
        return None
    return module.NativeLut(
        size,
        intensity.numerator,
        intensity.denominator,
        data,
    )


def resolve_creative_lut(
    reference: ClipCreativeLut,
    library: LutLibrary | None = None,
) -> ResolvedCreativeLut:
    """Resolve one reference to verified content, or raise its typed failure."""

    if not isinstance(reference, ClipCreativeLut):
        raise TypeError("reference must be a ClipCreativeLut")
    active = default_lut_library() if library is None else library
    if not isinstance(active, LutLibrary):
        raise TypeError("library must be a LutLibrary or None")
    resolution = active.resolve(reference)
    if resolution.grid is None:
        raise _parse_error(
            resolution.error_code or "lut_missing",
            f"creative LUT {reference.name!r} is not available",
        )
    return ResolvedCreativeLut(reference=reference, grid=resolution.grid)
