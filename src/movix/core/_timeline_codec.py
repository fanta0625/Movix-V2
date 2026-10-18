"""Project JSON v0.7 ``Track`` / ``Timeline`` document codec.

Owner: ``movix.core``. This module is the production consumer of
:mod:`._clip_codec`: it encodes and decodes the
``tracks[]`` / ``timeline`` document fragments, delegating every ``items[]``
entry to ``parse_clip`` / ``clip_document`` so the Clip document shape has
exactly one owner.

Status: **production reader/writer.** ``movix.project.v0.7`` is the only writer
format; the reader accepts only v0.7. v0.4 and v0.5 documents are
rejected structurally.

Wiring chain:

* upstream consumer of: :mod:`._clip_codec` (clip documents) and
  :mod:`._timeline` (graph value objects);
* production consumer: ``Project`` / ``Sequence`` assembly plus the
  semantic snapshot, which validates ``sequence.main_media_track_id`` through
  ``Timeline.validate_main_media_track_id``.

``timeline`` documents deliberately do **not** carry ``av_clip_links`` or a
main Track id: linked A/V is one Clip with two elements, and the main Media
Track id belongs to the Sequence fragment, not to the graph.
"""

from __future__ import annotations

from ._clip import Clip
from ._clip_codec import (
    clip_document,
    parse_clip,
    parse_track_kind,
)
from ._timeline import (
    Timeline,
    Track,
)
from ._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    _array,
    _boolean,
    _closed_mapping,
    _format_from_core,
    _join_path,
    _metadata_document,
    _parse_metadata,
    _parse_signed_rational,
    _signed_rational_document,
    _required,
    _require_closed_fields,
    _string,
)
from ._types import JSONValue
from .errors import CoreError

__all__ = (
    "TIMELINE_DOCUMENT_FIELDS",
    "TRACK_DOCUMENT_FIELDS",
    "parse_timeline",
    "parse_track",
    "timeline_document",
    "track_document",
)

TRACK_DOCUMENT_FIELDS = frozenset(
    {
        "id",
        "name",
        "kind",
        "locked",
        "sync_locked",
        "muted",
        "soloed",
        "audio_level_db",
        "metadata",
        "items",
    }
)
TIMELINE_DOCUMENT_FIELDS = frozenset({"id", "name", "metadata", "tracks"})


def track_document(track: Track) -> dict[str, JSONValue]:
    """Encode one ``Track`` as a closed v0.7 ``tracks[]`` document."""

    if not isinstance(track, Track):
        raise TypeError("track_document requires a Track")
    return {
        "id": track.id,
        "name": track.name,
        "kind": track.kind.value,
        "locked": track.locked,
        "sync_locked": track.sync_locked,
        "muted": track.muted,
        "soloed": track.soloed,
        "audio_level_db": _signed_rational_document(track.audio_level_db),
        "metadata": _metadata_document(track.metadata),
        "items": [clip_document(item) for item in track.items],
    }


def parse_track(
    value: object,
    path: str,
) -> Track:
    """Decode a closed ``tracks[]`` document into a ``Track``.

    Rejects legacy ``kind`` values (``video``/``audio``), any unknown field
    (including a residual ``av_clip_links``), and any Core graph invariant
    violation (Track kind vs Clip content mismatch, Subtitle Track mute/solo,
    duplicate Clip or Element IDs, overlapping Clip containers).
    """

    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(TRACK_DOCUMENT_FIELDS))
    kind = parse_track_kind(
        _required(data, "kind", f"{path}.kind"),
        f"{path}.kind",
    )

    items: list[Clip] = []
    for index, item in enumerate(
        _array(_required(data, "items", f"{path}.items"), f"{path}.items")
    ):
        items.append(
            parse_clip(
                item,
                f"{path}.items[{index}]",
            )
        )

    try:
        return Track(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            name=_string(
                _required(data, "name", f"{path}.name"),
                f"{path}.name",
            ),
            kind=kind,
            audio_level_db=_parse_signed_rational(
                _required(data, "audio_level_db", f"{path}.audio_level_db"),
                f"{path}.audio_level_db",
            ),
            items=items,
            metadata=_parse_metadata(
                _required(data, "metadata", f"{path}.metadata"),
                f"{path}.metadata",
            ),
            locked=_boolean(
                _required(data, "locked", f"{path}.locked"),
                f"{path}.locked",
            ),
            sync_locked=_boolean(
                _required(data, "sync_locked", f"{path}.sync_locked"),
                f"{path}.sync_locked",
            ),
            muted=_boolean(
                _required(data, "muted", f"{path}.muted"),
                f"{path}.muted",
            ),
            soloed=_boolean(
                _required(data, "soloed", f"{path}.soloed"),
                f"{path}.soloed",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def timeline_document(timeline: Timeline) -> dict[str, JSONValue]:
    """Encode one ``Timeline`` as a closed v0.7 ``timeline`` document."""

    if not isinstance(timeline, Timeline):
        raise TypeError("timeline_document requires a Timeline")
    return {
        "id": timeline.id,
        "name": timeline.name,
        "metadata": _metadata_document(timeline.metadata),
        "tracks": [track_document(track) for track in timeline.tracks],
    }


def parse_timeline(
    value: object,
    path: str,
) -> Timeline:
    """Decode a closed ``timeline`` document into a ``Timeline``."""

    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(TIMELINE_DOCUMENT_FIELDS))

    tracks: list[Track] = []
    for index, track in enumerate(
        _array(_required(data, "tracks", f"{path}.tracks"), f"{path}.tracks")
    ):
        tracks.append(
            parse_track(
                track,
                f"{path}.tracks[{index}]",
            )
        )

    try:
        return Timeline(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            name=_string(
                _required(data, "name", f"{path}.name"),
                f"{path}.name",
            ),
            tracks=tracks,
            metadata=_parse_metadata(
                _required(data, "metadata", f"{path}.metadata"),
                f"{path}.metadata",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error
