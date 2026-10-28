"""Clip-owned creative LUT reference and its exact intensity.

Owner: movix.core. This module owns the only persistent description of one
controlled creative 3D LUT applied to a video Clip (Color Contract §12):

* ``lut_id`` is the content identity of the LUT file - the ``sha256:`` digest
  token of the exact bytes that were validated when the user applied it. It is
  not a path, not a display name and not a lookup key into a mutable library,
  so a renamed or substituted file can never silently stand in for the applied
  content;
* ``name`` is the display label captured at apply time. It is presentation
  only: resolution never trusts it;
* ``size`` is the claimed 3D grid edge (``LUT_3D_SIZE``) the applied file
  declared, verified again when the resource is resolved;
* ``intensity`` is the exact blend amount between the unprocessed raster (0)
  and the full LUT result (1).

Nothing here reads a LUT file, interpolates a colour or touches Qt/PyAV. The
physical parse, content identity, library and resolution policy are owned by
``movix.media``; the single interpolation kernel is the shared native
compositor.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .errors import CoreError, ErrorCode

__all__ = (
    "CLIP_LUT_ID_PREFIX",
    "CLIP_LUT_MAX_SIZE",
    "CLIP_LUT_MIN_SIZE",
    "CLIP_LUT_NAME_MAX_LENGTH",
    "ClipCreativeLut",
)

#: Every persistent LUT identity starts with this prefix followed by 64
#: lower-case hex characters of the applied file's SHA-256 digest.
CLIP_LUT_ID_PREFIX = "sha256:"

#: First-batch 3D grid bounds. 2 is the smallest legal trilinear grid, 65 is
#: the largest size the controlled `.cube` subset accepts.
CLIP_LUT_MIN_SIZE = 2
CLIP_LUT_MAX_SIZE = 65

#: Bounded display label so a pathological TITLE cannot bloat the document.
CLIP_LUT_NAME_MAX_LENGTH = 120

_HEX_DIGITS = frozenset("0123456789abcdef")
_DIGEST_LENGTH = 64


def _lut_error(
    field_name: str,
    message: str,
    value: object,
    *,
    reason: str = "invalid_clip_lut",
) -> None:
    raise CoreError(
        ErrorCode.INVALID_CLIP,
        message,
        path=f"lut.{field_name}",
        details={"reason": reason, field_name: repr(value)},
    )


def is_creative_lut_id(value: object) -> bool:
    """Whether ``value`` is one canonical content-identity token."""

    if not isinstance(value, str) or not value.startswith(CLIP_LUT_ID_PREFIX):
        return False
    digest = value[len(CLIP_LUT_ID_PREFIX) :]
    return len(digest) == _DIGEST_LENGTH and set(digest) <= _HEX_DIGITS


@dataclass(frozen=True, slots=True)
class ClipCreativeLut:
    """One Clip-owned creative 3D LUT reference with its exact intensity.

    The value is the whole persistent LUT state of a Clip: a Clip carries at
    most one creative LUT, it is not an effect-stack entry, it cannot be
    reordered or duplicated, and there is no second copy of the same intent.
    """

    lut_id: str
    name: str
    size: int
    intensity: Fraction = Fraction(1)

    def __post_init__(self) -> None:
        if not is_creative_lut_id(self.lut_id):
            _lut_error(
                "lut_id",
                "lut_id must be a sha256 content identity token",
                self.lut_id,
                reason="invalid_clip_lut_id",
            )
        if not isinstance(self.name, str):
            _lut_error(
                "name",
                "name must be a string",
                self.name,
                reason="invalid_clip_lut_name",
            )
        label = self.name.strip()
        if not label or len(label) > CLIP_LUT_NAME_MAX_LENGTH:
            _lut_error(
                "name",
                "name must be a non-empty bounded display label",
                self.name,
                reason="invalid_clip_lut_name",
            )
        if any(character < " " for character in label):
            _lut_error(
                "name",
                "name must not contain control characters",
                self.name,
                reason="invalid_clip_lut_name",
            )
        if (
            isinstance(self.size, bool)
            or not isinstance(self.size, int)
            or not CLIP_LUT_MIN_SIZE <= self.size <= CLIP_LUT_MAX_SIZE
        ):
            _lut_error(
                "size",
                "size must be an integer 3D grid edge inside the "
                "supported range",
                self.size,
                reason="invalid_clip_lut_size",
            )
        if isinstance(self.intensity, bool) or not isinstance(
            self.intensity, Fraction
        ):
            _lut_error(
                "intensity",
                "intensity must be an exact Fraction",
                self.intensity,
                reason="invalid_clip_lut_intensity",
            )
        if self.intensity < 0 or self.intensity > 1:
            _lut_error(
                "intensity",
                "intensity must stay within [0, 1]",
                self.intensity,
                reason="invalid_clip_lut_intensity",
            )
        object.__setattr__(self, "name", label)

    @property
    def is_identity(self) -> bool:
        """Whether this reference contributes nothing at its current intensity."""

        return self.intensity == 0

    def with_intensity(self, intensity: Fraction) -> "ClipCreativeLut":
        """Return the same reference with one different exact intensity."""

        from dataclasses import replace

        return replace(self, intensity=intensity)
