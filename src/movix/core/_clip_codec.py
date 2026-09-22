"""Target Project JSON v0.5 ``Clip`` / ``Element`` codec (``OPEN-087``).

Owner: ``movix.core``. This module is the single place that encodes and decodes
the target ``clip`` / ``element`` document fragments described by
[Project JSON v0.5]. It reuses the existing exact ``Time`` / ``TimeRange`` /
metadata field codecs from :mod:`._project_document_fields` instead of
introducing a second numeric encoding.

Status: **production reader/writer.** This module is the codec behind
``Project.to_dict`` / ``Project.from_dict`` for the ``clip`` / ``element``
document fragments. The v0.4 ``MediaClip``/``TextClip``/``AVClipLink`` shape and
its codec are deleted; there is no compatibility reader or dual writer.

Element capacity (P1 = A, 2026-09-19) is enforced by ``Clip`` itself, so a
document with two video elements is rejected here through the same invariant a
construction path would hit, not by a codec-only rule.
"""

from __future__ import annotations

from collections.abc import Mapping

from ._clip import (
    AudioElement,
    Clip,
    ClipElement,
    TrackKind,
    SubtitleElement,
    VideoElement,
)
from ._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    _array,
    _boolean,
    _closed_mapping,
    _format_from_core,
    _invalid_field,
    _metadata_document,
    _parse_enum,
    _parse_metadata,
    _parse_range,
    _range_document,
    _required,
    _require_closed_fields,
    _string,
)
from ._types import JSONValue
from .enums import ConformPolicy
from .errors import CoreError

__all__ = (
    "CLIP_DOCUMENT_TYPE",
    "TRACK_KIND_MEDIA_TOKEN",
    "TRACK_KIND_SUBTITLE_TOKEN",
    "clip_document",
    "track_kind_token",
    "parse_clip",
    "parse_track_kind",
)

CLIP_DOCUMENT_TYPE = "clip"
TRACK_KIND_MEDIA_TOKEN = TrackKind.MEDIA.value
TRACK_KIND_SUBTITLE_TOKEN = TrackKind.SUBTITLE.value

_CLIP_FIELDS = {
    "type",
    "id",
    "name",
    "primary_element_id",
    "timeline_range",
    "elements",
    "metadata",
}
_ELEMENT_IDENTITY_FIELDS = {"kind", "id", "clip_range"}
_MEDIA_ELEMENT_FIELDS = _ELEMENT_IDENTITY_FIELDS | {
    "asset_id",
    "stream_id",
    "source_range",
    "conform",
}
_AUDIO_ELEMENT_FIELDS = _MEDIA_ELEMENT_FIELDS | {"muted"}
_SUBTITLE_ELEMENT_FIELDS = {"kind", "id", "text", "clip_range"}


def track_kind_token(clip: Clip) -> str:
    """Return the target ``TrackKind`` token required by ``clip``.

    ``TrackKind`` itself is switched to ``MEDIA``/``SUBTITLE`` only in the
    atomic cutover, so the token comes from the stable domain predicate
    :attr:`Clip.track_kind` rather than from a second enum.
    """

    if not isinstance(clip, Clip):
        raise TypeError("track_kind_token requires a Clip")
    return clip.track_kind.value


def parse_track_kind(value: object, path: str) -> TrackKind:
    """Decode a target ``TrackKind`` token, rejecting ``video``/``audio``."""

    token = _string(value, path)
    if token not in {
        TrackKind.MEDIA.value,
        TrackKind.SUBTITLE.value,
    }:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Track kind must be media or subtitle",
            path=path,
            details={"value": token},
        )
    return TrackKind(token)


def clip_document(clip: Clip) -> dict[str, JSONValue]:
    """Encode one ``Clip`` as a closed v0.5 ``type="clip"`` document."""

    if not isinstance(clip, Clip):
        raise TypeError("clip_document requires a Clip")
    return {
        "type": CLIP_DOCUMENT_TYPE,
        "id": clip.id,
        "name": clip.name,
        "primary_element_id": clip.primary_element_id,
        "timeline_range": _range_document(clip.timeline_range),
        "elements": [_element_document(element) for element in clip.elements],
        "metadata": _metadata_document(clip.metadata),
    }


def parse_clip(value: object, path: str) -> Clip:
    """Decode a closed v0.5 ``type="clip"`` document into a ``Clip``.

    Rejections are typed ``ProjectFormatError``: unknown or missing fields,
    wrong value types, an unsupported element ``kind``, and any ``Clip``
    invariant violation (empty ``elements``, unresolvable
    ``primary_element_id``, duplicate element IDs, ``clip_range`` outside the
    container, more than one video element, and so on).
    """

    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, _CLIP_FIELDS)
    document_type = _string(
        _required(data, "type", f"{path}.type"),
        f"{path}.type",
    )
    if document_type != CLIP_DOCUMENT_TYPE:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Composite clip document type must be clip",
            path=f"{path}.type",
            details={"value": document_type},
        )

    elements: list[ClipElement] = []
    for index, item in enumerate(
        _array(
            _required(data, "elements", f"{path}.elements"),
            f"{path}.elements",
        )
    ):
        elements.append(_parse_element(item, f"{path}.elements[{index}]"))

    try:
        return Clip(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            name=_string(
                _required(data, "name", f"{path}.name"),
                f"{path}.name",
            ),
            timeline_range=_parse_range(
                _required(data, "timeline_range", f"{path}.timeline_range"),
                f"{path}.timeline_range",
            ),
            elements=elements,
            primary_element_id=_string(
                _required(
                    data,
                    "primary_element_id",
                    f"{path}.primary_element_id",
                ),
                f"{path}.primary_element_id",
            ),
            metadata=_parse_metadata(
                _required(data, "metadata", f"{path}.metadata"),
                f"{path}.metadata",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _element_document(element: ClipElement) -> dict[str, JSONValue]:
    if isinstance(element, SubtitleElement):
        return {
            "kind": element.kind.value,
            "id": element.id,
            "text": element.text,
            "clip_range": _range_document(element.clip_range),
        }
    document: dict[str, JSONValue] = {
        "kind": element.kind.value,
        "id": element.id,
        "asset_id": element.asset_id,
        "stream_id": element.stream_id,
        "source_range": _range_document(element.source_range),
        "clip_range": _range_document(element.clip_range),
        "conform": element.conform.value,
    }
    if isinstance(element, AudioElement):
        document["muted"] = element.muted
    return document


def _parse_element(value: object, path: str) -> ClipElement:
    data = _closed_mapping(value, path, None)
    kind = _string(_required(data, "kind", f"{path}.kind"), f"{path}.kind")
    if kind == "video":
        _require_closed_fields(data, path, _MEDIA_ELEMENT_FIELDS)
        return _parse_video_element(data, path)
    if kind == "audio":
        _require_closed_fields(data, path, _AUDIO_ELEMENT_FIELDS)
        return _parse_audio_element(data, path)
    if kind == "subtitle":
        _require_closed_fields(data, path, _SUBTITLE_ELEMENT_FIELDS)
        return _parse_subtitle_element(data, path)
    raise ProjectFormatError(
        ProjectFormatErrorCode.INVALID_FIELD,
        "Element kind must be video, audio or subtitle",
        path=f"{path}.kind",
        details={"value": kind},
    )


def _parse_video_element(
    data: Mapping[str, object], path: str
) -> VideoElement:
    fields = _element_identity_fields(data, path)
    try:
        return VideoElement(
            id=fields["id"],
            asset_id=fields["asset_id"],
            stream_id=fields["stream_id"],
            source_range=fields["source_range"],
            clip_range=fields["clip_range"],
            conform=fields["conform"],
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_audio_element(
    data: Mapping[str, object], path: str
) -> AudioElement:
    fields = _element_identity_fields(data, path)
    muted = _boolean(
        _required(data, "muted", f"{path}.muted"),
        f"{path}.muted",
    )
    try:
        return AudioElement(
            id=fields["id"],
            asset_id=fields["asset_id"],
            stream_id=fields["stream_id"],
            source_range=fields["source_range"],
            clip_range=fields["clip_range"],
            conform=fields["conform"],
            muted=muted,
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_subtitle_element(
    data: Mapping[str, object], path: str
) -> SubtitleElement:
    try:
        return SubtitleElement(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            text=_string(
                _required(data, "text", f"{path}.text"),
                f"{path}.text",
            ),
            clip_range=_parse_range(
                _required(data, "clip_range", f"{path}.clip_range"),
                f"{path}.clip_range",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _element_identity_fields(
    data: Mapping[str, object], path: str
) -> dict[str, object]:
    conform = _parse_enum(
        ConformPolicy,
        _required(data, "conform", f"{path}.conform"),
        f"{path}.conform",
    )
    if not isinstance(conform, ConformPolicy):  # pragma: no cover - defensive
        _invalid_field(f"{path}.conform", conform, "conform policy")
    return {
        "id": _string(_required(data, "id", f"{path}.id"), f"{path}.id"),
        "asset_id": _string(
            _required(data, "asset_id", f"{path}.asset_id"),
            f"{path}.asset_id",
        ),
        "stream_id": _string(
            _required(data, "stream_id", f"{path}.stream_id"),
            f"{path}.stream_id",
        ),
        "source_range": _parse_range(
            _required(data, "source_range", f"{path}.source_range"),
            f"{path}.source_range",
        ),
        "clip_range": _parse_range(
            _required(data, "clip_range", f"{path}.clip_range"),
            f"{path}.clip_range",
        ),
        "conform": conform,
    }
