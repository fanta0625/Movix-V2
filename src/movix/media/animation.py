"""Controlled animation (Lottie) resource resolution and rasterization.

Owner: ``movix.media``. This module is the only Python consumer of the native
``lottie`` module and the only entry Preview, Export and the Media Panel use to
turn one animation resource into pixels.

It owns three things and nothing else:

* **import probe** - one local file is read once, hashed as content identity and
  validated by the native controlled-subset validator before it may become a
  Core ``AnimationResource``;
* **three-state resolution** - ``RESOLVED`` / ``MISSING`` / ``CORRUPT`` with
  typed failures. A resource whose bytes no longer match the persisted SHA-256,
  whose metadata changed or which now contains an unsupported feature is never
  silently rendered: Preview shows a typed placeholder and Export blocks;
* **one raster entry** - one exact animation-local frame at one requested output
  size, returning straight-alpha RGBA bytes ready for the shared graphics stage.

Time mapping, looping, speed, placement, opacity and Fade are Core's; this
module never reads a clock and never decides which frame is shown.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from pathlib import Path

from movix.core import (
    ANIMATION_FORMAT_LOTTIE_JSON,
    ANIMATION_RESOURCE_MAX_BYTES,
    AnimationResource,
    AnimationStickerObject,
    FrameRate,
    LocalSemanticMediaTarget,
    ProgramCanvas,
    Time,
    animation_source_frame,
)

from ._native import load_native_module
from .errors import MediaError, _media_error

__all__ = (
    "ANIMATION_RESOURCE_CORRUPT",
    "ANIMATION_RESOURCE_MISSING",
    "ANIMATION_RESOURCE_UNREADABLE",
    "AnimationDocumentProbe",
    "AnimationRaster",
    "AnimationResourceResolution",
    "AnimationResourceResolver",
    "AnimationResourceState",
    "ANIMATION_STICKER_MAX_RASTER_WIDTH",
    "animation_resource_resolution",
    "probe_animation_document",
    "probe_animation_target",
    "render_animation_frame",
    "render_animation_sticker",
)

ANIMATION_RESOURCE_MISSING = "animation_resource_missing"
ANIMATION_RESOURCE_CORRUPT = "animation_resource_corrupt"
ANIMATION_RESOURCE_UNREADABLE = "animation_resource_unreadable"


class AnimationResourceState(str, Enum):
    """Closed three-state resolution of one animation resource."""

    RESOLVED = "resolved"
    MISSING = "missing"
    CORRUPT = "corrupt"


@dataclass(frozen=True, slots=True)
class AnimationDocumentProbe:
    """The exact facts one validated animation document declares."""

    content_sha256: str
    width: int
    height: int
    frame_count: int
    frame_rate: FrameRate
    format: str = ANIMATION_FORMAT_LOTTIE_JSON


@dataclass(frozen=True, slots=True)
class AnimationResourceResolution:
    """One typed resolution of a persistent animation resource.

    ``document`` is the exact validated byte content, present only in the
    ``RESOLVED`` state. ``code``/``message`` explain a ``MISSING`` or
    ``CORRUPT`` state and are never empty for those states.
    """

    state: AnimationResourceState
    resource: AnimationResource
    document: bytes | None = None
    code: str = ""
    message: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.state, AnimationResourceState):
            raise TypeError("state must be an AnimationResourceState")
        if not isinstance(self.resource, AnimationResource):
            raise TypeError("resource must be an AnimationResource")
        if self.state is AnimationResourceState.RESOLVED:
            if not isinstance(self.document, bytes):
                raise ValueError("a resolved resource requires document bytes")
            return
        if self.document is not None:
            raise ValueError("a failed resource must not carry bytes")
        if not self.code:
            raise ValueError("a failed resource requires a typed code")

    @property
    def is_resolved(self) -> bool:
        return self.state is AnimationResourceState.RESOLVED


@dataclass(frozen=True, slots=True)
class AnimationRaster:
    """One rasterized animation frame in straight-alpha RGBA."""

    width: int
    height: int
    rgba: bytes

    def __post_init__(self) -> None:
        if self.width < 1 or self.height < 1:
            raise ValueError("raster dimensions must be positive")
        if not isinstance(self.rgba, bytes):
            raise TypeError("rgba must be bytes")
        if len(self.rgba) != self.width * self.height * 4:
            raise ValueError("rgba must be tightly packed RGBA")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_document(path: Path) -> bytes:
    if not path.is_file():
        raise _media_error(
            ANIMATION_RESOURCE_MISSING,
            "Animation document does not exist",
            details={"path": str(path)},
        )
    try:
        data = path.read_bytes()
    except OSError as error:
        raise _media_error(
            ANIMATION_RESOURCE_UNREADABLE,
            "Animation document could not be read",
            details={"path": str(path), "message": str(error)},
        ) from error
    if len(data) > ANIMATION_RESOURCE_MAX_BYTES:
        raise _media_error(
            "lottie_resource_too_large",
            "Animation document is above the supported maximum size",
            details={
                "bytes": len(data),
                "maximum": ANIMATION_RESOURCE_MAX_BYTES,
            },
        )
    return data


def _inspect(data: bytes) -> AnimationDocumentProbe:
    module = load_native_module()
    try:
        width, height, frame_count, rate_numerator, rate_denominator = (
            module.lottie_inspect(data)
        )
    except module.NativeLottieError as error:
        args = getattr(error, "args", ())
        code = str(args[0]) if args else "lottie_document_invalid"
        message = str(args[1]) if len(args) > 1 else code
        feature = str(args[2]) if len(args) > 2 else ""
        raise _media_error(
            code,
            message,
            details={"feature": feature} if feature else None,
        ) from None
    return AnimationDocumentProbe(
        content_sha256=_sha256(data),
        width=int(width),
        height=int(height),
        frame_count=int(frame_count),
        frame_rate=FrameRate(int(rate_numerator), int(rate_denominator)),
    )


def probe_animation_document(data: bytes) -> AnimationDocumentProbe:
    """Validate one in-memory animation document without any side effect."""

    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    if not data:
        raise _media_error(
            "lottie_document_invalid", "Animation document is empty"
        )
    if len(data) > ANIMATION_RESOURCE_MAX_BYTES:
        raise _media_error(
            "lottie_resource_too_large",
            "Animation document is above the supported maximum size",
            details={
                "bytes": len(data),
                "maximum": ANIMATION_RESOURCE_MAX_BYTES,
            },
        )
    return _inspect(data)


def probe_animation_target(
    target: LocalSemanticMediaTarget,
) -> AnimationDocumentProbe:
    """Read, hash and validate one local animation file for import."""

    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("target must be a LocalSemanticMediaTarget")
    return _inspect(_read_document(Path(target.normalized_absolute_path)))


def _corrupt(resource: AnimationResource, code: str, message: str):
    return AnimationResourceResolution(
        state=AnimationResourceState.CORRUPT,
        resource=resource,
        code=code,
        message=message,
    )


def animation_resource_resolution(
    resource: AnimationResource,
) -> AnimationResourceResolution:
    """Resolve one resource to its exact validated bytes or a typed failure."""

    if not isinstance(resource, AnimationResource):
        raise TypeError("resource must be an AnimationResource")
    path = Path(resource.semantic_media_target.normalized_absolute_path)
    if not path.is_file():
        return AnimationResourceResolution(
            state=AnimationResourceState.MISSING,
            resource=resource,
            code=ANIMATION_RESOURCE_MISSING,
            message="Animation document is not available",
        )
    try:
        data = path.read_bytes()
    except OSError as error:
        return AnimationResourceResolution(
            state=AnimationResourceState.MISSING,
            resource=resource,
            code=ANIMATION_RESOURCE_UNREADABLE,
            message=f"Animation document could not be read: {error}",
        )
    if _sha256(data) != resource.content_sha256:
        return _corrupt(
            resource,
            ANIMATION_RESOURCE_CORRUPT,
            "Animation document content no longer matches the imported bytes",
        )
    try:
        probe = _inspect(data)
    except MediaError as error:
        return _corrupt(resource, error.code, error.message)
    if (
        probe.width != resource.width
        or probe.height != resource.height
        or probe.frame_count != resource.frame_count
        or probe.frame_rate != resource.frame_rate
    ):
        return _corrupt(
            resource,
            ANIMATION_RESOURCE_CORRUPT,
            "Animation document metadata no longer matches the imported facts",
        )
    return AnimationResourceResolution(
        state=AnimationResourceState.RESOLVED,
        resource=resource,
        document=data,
    )


def render_animation_frame(
    resolution: AnimationResourceResolution,
    *,
    frame: int,
    width: int,
    height: int,
) -> AnimationRaster:
    """Rasterize one exact animation-local frame at the requested size.

    The caller has already resolved the resource and chosen the frame through
    the Core time mapping. ``frame`` must be inside the resource's accepted
    range; the native layer repeats that check so a caller bug cannot render an
    out-of-range frame.
    """

    if not isinstance(resolution, AnimationResourceResolution):
        raise TypeError(
            "resolution must be an AnimationResourceResolution"
        )
    if not resolution.is_resolved or resolution.document is None:
        raise _media_error(
            resolution.code or ANIMATION_RESOURCE_MISSING,
            resolution.message or "Animation resource is not resolved",
        )
    if isinstance(frame, bool) or not isinstance(frame, int):
        raise TypeError("frame must be an integer")
    if frame < 0 or frame >= resolution.resource.frame_count:
        raise _media_error(
            "lottie_frame_out_of_range",
            "Animation frame is outside the accepted range",
            details={
                "frame": frame,
                "frame_count": resolution.resource.frame_count,
            },
        )
    module = load_native_module()
    try:
        rgba = module.lottie_render_frame(
            resolution.document, width, height, frame
        )
    except module.NativeLottieError as error:
        args = getattr(error, "args", ())
        code = str(args[0]) if args else "lottie_render_failed"
        message = str(args[1]) if len(args) > 1 else code
        raise _media_error(code, message) from None
    return AnimationRaster(width=width, height=height, rgba=bytes(rgba))


ANIMATION_STICKER_MAX_RASTER_WIDTH = 1920
"""Upper bound for one sticker frame raster width.

The shared graphics stage rescales the raster to the exact Program display
rectangle, so a bounded raster keeps memory and native render cost predictable
without changing placement or alpha semantics.
"""


class AnimationResourceResolver:
    """Resolve resources once per unchanged file identity (session cache).

    The cache key is the resource identity plus the file's current
    ``(size, mtime_ns)`` signature: an edited, replaced or deleted file always
    re-resolves, while Preview's per-frame projection does not re-read an
    unchanged document. Nothing here is Project state; Export freezes the
    resolution it obtains at plan-build time.
    """

    def __init__(self) -> None:
        self._entries: dict[
            str, tuple[tuple[int, int] | None, AnimationResourceResolution]
        ] = {}

    def clear(self) -> None:
        self._entries.clear()

    def invalidate(self, resource_id: str) -> None:
        self._entries.pop(resource_id, None)

    def resolve(self, resource: AnimationResource) -> AnimationResourceResolution:
        if not isinstance(resource, AnimationResource):
            raise TypeError("resource must be an AnimationResource")
        path = Path(resource.semantic_media_target.normalized_absolute_path)
        try:
            stat = path.stat()
            signature = (stat.st_size, stat.st_mtime_ns)
        except OSError:
            signature = None
        cached = self._entries.get(resource.id)
        if cached is not None and cached[0] == signature:
            return cached[1]
        resolution = animation_resource_resolution(resource)
        self._entries[resource.id] = (signature, resolution)
        return resolution


def _display_raster_size(canvas: ProgramCanvas) -> tuple[int, int]:
    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    scaled = (
        Fraction(canvas.width_pixels) * canvas.pixel_aspect_ratio
    )
    width = (scaled + Fraction(1, 2)).__floor__()
    return int(width), canvas.height_pixels


def _rounded(value: Fraction) -> int:
    return (value + Fraction(1, 2)).__floor__()


def render_animation_sticker(
    resolution: AnimationResourceResolution,
    *,
    sticker: AnimationStickerObject,
    at: Time,
    canvas: ProgramCanvas,
) -> "object | None":
    """Render one sticker's frame for one Program time.

    Returns ``None`` when the object is not active at ``at``. Otherwise the
    animation-local frame is chosen by the one Core mapping and rasterized by the
    single media entry at a bounded resolution derived from the sticker's own
    display width, so Preview and Export share one projection.
    """

    from .graphics_rendering import AnimationStickerRaster

    if not isinstance(sticker, AnimationStickerObject):
        raise TypeError("sticker must be an AnimationStickerObject")
    if not isinstance(resolution, AnimationResourceResolution):
        raise TypeError(
            "resolution must be an AnimationResourceResolution"
        )
    resource = resolution.resource
    if resource.id != sticker.resource_id:
        raise _media_error(
            "animation_resource_mismatch",
            "Animation resolution does not belong to this sticker",
            details={
                "resource_id": sticker.resource_id,
                "resolved_id": resource.id,
            },
        )
    frame = animation_source_frame(
        frame_count=resource.frame_count,
        frame_rate=resource.frame_rate,
        playback=sticker.playback,
        timeline_range=sticker.timeline_range,
        at=at,
    )
    if frame is None:
        return None
    if not resolution.is_resolved:
        raise _media_error(
            resolution.code or ANIMATION_RESOURCE_MISSING,
            resolution.message or "Animation resource is not resolved",
            details={"resource_id": resource.id},
        )
    display_width, display_height = _display_raster_size(canvas)
    target_width = _rounded(
        sticker.width_fraction * Fraction(display_width)
    )
    target_height = _rounded(
        Fraction(target_width) * Fraction(resource.height, resource.width)
    )
    raster_width = max(1, min(target_width, ANIMATION_STICKER_MAX_RASTER_WIDTH))
    raster_height = max(
        1,
        _rounded(
            Fraction(raster_width) * Fraction(resource.height, resource.width)
        ),
    )
    raster = render_animation_frame(
        resolution,
        frame=frame,
        width=raster_width,
        height=raster_height,
    )
    return AnimationStickerRaster(
        raster=raster,
        source_width=resource.width,
        source_height=resource.height,
    )
