"""Sequence cover-frame resource owner (EDL-UC-001).

Owner: ``movix.app``. Core owns the persistent *selection*
(:class:`movix.core.SequenceCoverFrame`); this module owns the managed derived
resource that selection points at and the freshness policy that keeps the
poster explainable.

Boundaries:

* the picture is published to a content-addressed per-user store
  (``<app-data>/covers/<sha256>.png``) **before** a Project transaction can
  reference it, so a failed publish can never leave an unresolvable cover;
* the stored bytes are the only image truth; the reference carries their
  content identity and exact raster size, and a read verifies both instead of
  falling back to another file or to "no cover";
* freshness compares the program-content digest recorded at capture time with
  the current Project. Any later semantic edit marks the cover stale, so a
  poster is never silently presented as if it still described this Sequence.

Nothing here reads Qt, writes Project state or captures a monitor draft: the
caller supplies already accepted, already encoded Program-frame bytes.
"""

from __future__ import annotations

import hashlib
import os
import struct
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from movix.core import (
    SequenceCoverFrame,
    Time,
    create_cover_content_digest,
    Project,
)

__all__ = (
    "COVER_FRAME_STORE_SCHEMA",
    "CoverFrameError",
    "CoverFrameErrorCode",
    "CoverFrameImage",
    "CoverFrameState",
    "CoverFrameStore",
    "CoverFrameView",
    "build_sequence_cover_frame",
    "default_cover_frame_store",
    "evaluate_cover_frame",
    "publish_cover_frame_image",
    "read_cover_frame_image",
)

COVER_FRAME_STORE_SCHEMA = "movix.cover_frame_store.v1"

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_IHDR = b"IHDR"
_MAX_COVER_IMAGE_BYTES = 32 * 1024 * 1024


class CoverFrameErrorCode(str, Enum):
    """Closed failure codes of the cover-frame resource owner."""

    INVALID_IMAGE = "cover_image_invalid"
    STORE_UNAVAILABLE = "cover_store_unavailable"
    PUBLISH_FAILED = "cover_publish_failed"
    MISSING = "cover_image_missing"
    CORRUPT = "cover_image_corrupt"
    CANDIDATE_STALE = "cover_candidate_stale"


class CoverFrameError(Exception):
    """Typed failure of the managed cover-frame resource."""

    def __init__(self, code: CoverFrameErrorCode, message: str, **details: object):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = dict(details)


class CoverFrameState(str, Enum):
    """Projected freshness of one persisted cover selection."""

    CURRENT = "current"
    STALE = "stale"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class CoverFrameImage:
    """Content identity of one published cover image resource."""

    sha256: str
    width: int
    height: int
    byte_size: int

    def __post_init__(self) -> None:
        if not isinstance(self.sha256, str) or len(self.sha256) != 64:
            raise ValueError("sha256 must be a 64-character hex digest")
        int(self.sha256, 16)
        for field_name in ("width", "height", "byte_size"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{field_name} must be a positive integer")


@dataclass(frozen=True, slots=True)
class CoverFrameView:
    """One persisted cover selection plus its current resource state."""

    cover: SequenceCoverFrame
    state: CoverFrameState

    def __post_init__(self) -> None:
        if not isinstance(self.cover, SequenceCoverFrame):
            raise TypeError("cover must be a SequenceCoverFrame")
        if not isinstance(self.state, CoverFrameState):
            raise TypeError("state must be a CoverFrameState")

    @property
    def is_current(self) -> bool:
        return self.state is CoverFrameState.CURRENT


def _png_dimensions(data: bytes) -> tuple[int, int] | None:
    """Return the IHDR raster size of one PNG payload, or ``None``.

    Only the fixed header is inspected: the resource owner must never decode or
    guess an image, it only needs to prove the stored bytes are a PNG of the
    exact size the reference claims.
    """

    if len(data) < 33 or not data.startswith(_PNG_SIGNATURE):
        return None
    length, chunk = struct.unpack(">I4s", data[8:16])
    if chunk != _PNG_IHDR or length != 13:
        return None
    width, height = struct.unpack(">II", data[16:24])
    if width <= 0 or height <= 0:
        return None
    return (width, height)


class CoverFrameStore:
    """Content-addressed store of published cover images.

    ``directory=None`` models an unavailable per-user location instead of
    writing somewhere unexpected; every operation then fails with
    ``STORE_UNAVAILABLE`` and no reference can be created.
    """

    def __init__(self, directory: Path | None) -> None:
        if directory is not None and not isinstance(directory, Path):
            raise TypeError("directory must be a Path or None")
        self._directory = directory

    @property
    def directory(self) -> Path | None:
        return self._directory

    def path_for(self, sha256: str) -> Path | None:
        """Return the exact file path of one content identity, if available."""

        if self._directory is None:
            return None
        if not isinstance(sha256, str) or len(sha256) != 64:
            raise ValueError("sha256 must be a 64-character hex digest")
        int(sha256, 16)
        return self._directory / f"{sha256}.png"

    def publish(self, data: bytes) -> CoverFrameImage:
        """Atomically publish one PNG payload and return its identity.

        Publication is ``temp file + replace`` inside the store directory, so a
        reader never observes a partially written image and a failure leaves no
        file behind. An already published identical payload is not rewritten.
        """

        if not isinstance(data, bytes):
            raise TypeError("data must be bytes")
        if len(data) > _MAX_COVER_IMAGE_BYTES:
            raise CoverFrameError(
                CoverFrameErrorCode.INVALID_IMAGE,
                "Cover image payload is larger than the supported budget",
                byte_size=len(data),
            )
        dimensions = _png_dimensions(data)
        if dimensions is None:
            raise CoverFrameError(
                CoverFrameErrorCode.INVALID_IMAGE,
                "Cover image payload is not a readable PNG",
            )
        directory = self._directory
        if directory is None:
            raise CoverFrameError(
                CoverFrameErrorCode.STORE_UNAVAILABLE,
                "The cover image store location is unavailable",
            )
        digest = hashlib.sha256(data).hexdigest()
        target = directory / f"{digest}.png"
        if target.is_file():
            try:
                if hashlib.sha256(target.read_bytes()).hexdigest() == digest:
                    return CoverFrameImage(
                        digest, dimensions[0], dimensions[1], len(data)
                    )
            except OSError:
                pass
        temporary = directory / f".{digest}.tmp"
        try:
            directory.mkdir(parents=True, exist_ok=True)
            with temporary.open("wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
        except OSError as error:
            try:
                temporary.unlink()
            except OSError:
                pass
            raise CoverFrameError(
                CoverFrameErrorCode.PUBLISH_FAILED,
                "The cover image could not be published",
                detail=str(error),
            ) from error
        return CoverFrameImage(digest, dimensions[0], dimensions[1], len(data))

    def read(self, sha256: str, width: int, height: int) -> bytes:
        """Return the published bytes, verifying identity and raster size.

        A missing or substituted file is a typed failure: the caller reports the
        cover as unavailable instead of showing another picture or silently
        exporting a poster that does not describe this Sequence.
        """

        for field_name, value in (("width", width), ("height", height)):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{field_name} must be a positive integer")
        path = self.path_for(sha256)
        if path is None:
            raise CoverFrameError(
                CoverFrameErrorCode.STORE_UNAVAILABLE,
                "The cover image store location is unavailable",
            )
        try:
            data = path.read_bytes()
        except OSError as error:
            raise CoverFrameError(
                CoverFrameErrorCode.MISSING,
                "The cover image is missing from the cover store",
                sha256=sha256,
                detail=str(error),
            ) from error
        if hashlib.sha256(data).hexdigest() != sha256:
            raise CoverFrameError(
                CoverFrameErrorCode.CORRUPT,
                "The stored cover image does not match its content identity",
                sha256=sha256,
            )
        if _png_dimensions(data) != (width, height):
            raise CoverFrameError(
                CoverFrameErrorCode.CORRUPT,
                "The stored cover image does not match its recorded raster size",
                sha256=sha256,
            )
        return data

    def contains(self, sha256: str, width: int, height: int) -> bool:
        """Whether the exact published payload is readable right now."""

        try:
            self.read(sha256, width, height)
        except CoverFrameError:
            return False
        return True


_DEFAULT_STORE: CoverFrameStore | None = None


def _default_user_cover_root() -> Path | None:
    """Return the per-user writable cover directory for this platform.

    ``MOVIX_COVER_DIR`` overrides it (tests and packaging harnesses); an
    unavailable home directory disables the store instead of writing somewhere
    unexpected.
    """

    override = os.environ.get("MOVIX_COVER_DIR")
    if override:
        return Path(override)
    try:
        home = Path.home()
    except (RuntimeError, KeyError):  # pragma: no cover - defensive
        return None
    if os.name == "nt":
        base = Path(
            os.environ.get("LOCALAPPDATA", home / "AppData" / "Local")
        )
        return base / "Movix" / "covers"
    return home / ".local" / "share" / "movix" / "covers"


def default_cover_frame_store() -> CoverFrameStore:
    """Return the process-wide cover store.

    Consumers that need isolation (tests, batch tools) construct their own
    ``CoverFrameStore`` instead.
    """

    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        _DEFAULT_STORE = CoverFrameStore(_default_user_cover_root())
    return _DEFAULT_STORE


def publish_cover_frame_image(
    store: CoverFrameStore, data: bytes
) -> CoverFrameImage:
    """Publish one accepted Program-frame PNG payload."""

    if not isinstance(store, CoverFrameStore):
        raise TypeError("store must be a CoverFrameStore")
    return store.publish(data)


def read_cover_frame_image(
    store: CoverFrameStore, cover: SequenceCoverFrame
) -> bytes:
    """Read the published payload of one persisted cover selection."""

    if not isinstance(store, CoverFrameStore):
        raise TypeError("store must be a CoverFrameStore")
    if not isinstance(cover, SequenceCoverFrame):
        raise TypeError("cover must be a SequenceCoverFrame")
    return store.read(cover.image_sha256, cover.image_width, cover.image_height)


def build_sequence_cover_frame(
    project: Project,
    *,
    frame: Time,
    image_sha256: str,
    image_width: int,
    image_height: int,
    content_digest: str,
) -> SequenceCoverFrame:
    """Bind one captured accepted frame to the identity it was captured with.

    ``content_digest`` is the program-content digest observed **together with**
    the picture, never one re-derived at confirmation time. A candidate that was
    captured before a Project edit must not borrow the current Project's identity
    and look fresh: a digest that no longer matches the current program content
    is the typed ``cover_candidate_stale`` rejection, so the caller captures the
    frame again instead of publishing an outdated poster as current.

    Core validates the Program time against the Sequence edit rate when the
    value is committed, so a misaligned capture can never be persisted.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(image_sha256, str):
        raise TypeError("image_sha256 must be a string")
    if (
        not isinstance(content_digest, str)
        or len(content_digest) != 64
    ):
        raise ValueError("content_digest must be a 64-character hex digest")
    int(content_digest, 16)
    current = create_cover_content_digest(project)
    if content_digest != current:
        raise CoverFrameError(
            CoverFrameErrorCode.CANDIDATE_STALE,
            "The cover candidate was captured before the Project changed",
            expected_content_digest=current,
            candidate_content_digest=content_digest,
        )
    return SequenceCoverFrame(
        frame=frame,
        image_sha256=image_sha256,
        image_width=image_width,
        image_height=image_height,
        content_digest=content_digest,
    )


def evaluate_cover_frame(
    project: Project,
    store: CoverFrameStore,
) -> CoverFrameView | None:
    """Return the persisted cover selection and its projected state.

    ``None`` means the Sequence has no cover. Otherwise the resource is
    verified first (a missing/substituted image is ``UNAVAILABLE``) and the
    stored program-content digest decides staleness, so the state never claims a
    fresh poster after an edit that could change the picture.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(store, CoverFrameStore):
        raise TypeError("store must be a CoverFrameStore")
    cover = project.sequence.cover_frame
    if cover is None:
        return None
    if not store.contains(
        cover.image_sha256, cover.image_width, cover.image_height
    ):
        return CoverFrameView(cover, CoverFrameState.UNAVAILABLE)
    if cover.content_digest != create_cover_content_digest(project):
        return CoverFrameView(cover, CoverFrameState.STALE)
    return CoverFrameView(cover, CoverFrameState.CURRENT)
