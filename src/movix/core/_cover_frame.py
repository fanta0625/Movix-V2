"""Sequence-owned poster/cover frame selection (EDL-UC-001).

Owner: ``movix.core``. A cover frame is the *persistent selection* of one
Program picture of the current Sequence. This module owns only the exact
selection facts; the encoded picture itself is a managed derived resource in a
content-addressed per-user store owned by ``movix.app.cover_frame``.

Why the selection is persistent but the pixels are not:

* the picture must survive Save/Reopen without embedding megabytes of image
  data in the Project document, so the document stores the content identity of
  the published image plus the exact Program time it was captured from;
* the selection must stay explainable after later edits, so it also records the
  Project semantic digest of the *program content* at capture time. Comparing
  that digest with the current content is how an edit marks the cover stale
  without silently showing a picture that no longer describes this Sequence;
* the cover never takes part in program evaluation: it adds no Clip, does not
  extend the Sequence duration and never changes the Timeline.

Every illegal value is a typed ``CoreError`` so no Project mutation can persist
a cover reference that cannot be resolved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import CoreError, ErrorCode
from .time import Time

__all__ = ("SEQUENCE_COVER_FRAME_MAX_IMAGE_EDGE", "SequenceCoverFrame")

#: Guard against an unrepresentable canvas raster in a cover reference.
SEQUENCE_COVER_FRAME_MAX_IMAGE_EDGE = 32_768

_DIGEST_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _cover_error(field_name: str, message: str, *, reason: str, value=None):
    raise CoreError(
        ErrorCode.INVALID_PROJECT,
        message,
        path=f"sequence.cover_frame.{field_name}",
        details={"reason": reason, field_name: repr(value)},
    )


@dataclass(frozen=True, slots=True)
class SequenceCoverFrame:
    """One persistent cover-frame selection of the owning Sequence.

    ``frame`` is the exact Program time the picture was captured from and must
    already be aligned to the Sequence edit rate (the app layer resolves the
    capture to an edit frame; Core rejects a misaligned value through
    ``Project``/codec validation instead of guessing one).

    ``image_sha256`` is the content identity of the published image resource,
    ``image_width``/``image_height`` are its exact raster dimensions, and
    ``content_digest`` is the program-content digest of the Project at capture
    time. None of these is a replacement for another: the identity proves which
    bytes are shown, the dimensions let a consumer reject a substituted image,
    and the digest is what makes an edit after the capture explicit instead of
    silently changing the poster.
    """

    frame: Time
    image_sha256: str
    image_width: int
    image_height: int
    content_digest: str

    def __post_init__(self) -> None:
        if not isinstance(self.frame, Time):
            _cover_error(
                "frame",
                "Cover frame must be an exact Time",
                reason="invalid_sequence_cover_frame",
                value=self.frame,
            )
        if self.frame < Time.zero():
            _cover_error(
                "frame",
                "Cover frame must not be negative",
                reason="invalid_sequence_cover_frame",
                value=self.frame,
            )
        for field_name in ("image_sha256", "content_digest"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not _DIGEST_PATTERN.fullmatch(value):
                _cover_error(
                    field_name,
                    f"Cover frame {field_name} must be 64 lowercase hex digits",
                    reason="invalid_sequence_cover_frame",
                    value=value,
                )
        for field_name in ("image_width", "image_height"):
            value = getattr(self, field_name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value <= 0
                or value > SEQUENCE_COVER_FRAME_MAX_IMAGE_EDGE
            ):
                _cover_error(
                    field_name,
                    "Cover frame image edge must be a positive integer",
                    reason="invalid_sequence_cover_frame",
                    value=value,
                )

    @property
    def image_size(self) -> tuple[int, int]:
        """Return the exact stored raster size as ``(width, height)``."""

        return (self.image_width, self.image_height)
