"""Project JSON v0.9 ``Track`` / ``Timeline`` document codec.

Owner: ``movix.core``. This module is the production consumer of
:mod:`._clip_codec`: it encodes and decodes the
``tracks[]`` / ``timeline`` document fragments, delegating every ``items[]``
entry to ``parse_clip`` / ``clip_document`` so the Clip document shape has
exactly one owner.

Status: **production reader/writer.** ``movix.project.v0.11`` is the only writer
format; the reader accepts only v0.9. v0.4 and v0.5 documents are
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

from ._caption import CaptionTrack
from ._caption_codec import caption_document, parse_caption
from ._graphics import GraphicsTrack
from ._graphics_codec import graphics_document, parse_graphics
from ._clip import Clip
from ._clip_codec import (
    clip_document,
    parse_clip,
)
from ._timeline import (
    Timeline,
    Track,
)
from ._transition import (
    Transition,
    TransitionAlignment,
    TransitionColor,
    TransitionKind,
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
from .enums import TrackKind
from .errors import CoreError

__all__ = (
    "TIMELINE_DOCUMENT_FIELDS",
    "TRACK_DOCUMENT_FIELDS",
    "TRACK_KIND_CAPTION_TOKEN",
    "TRACK_KIND_GRAPHICS_TOKEN",
    "TRACK_KIND_MEDIA_TOKEN",
    "parse_timeline",
    "parse_track",
    "parse_track_kind",
    "timeline_document",
    "track_document",
)

TRACK_KIND_MEDIA_TOKEN = TrackKind.MEDIA.value
TRACK_KIND_CAPTION_TOKEN = TrackKind.CAPTION.value
TRACK_KIND_GRAPHICS_TOKEN = TrackKind.GRAPHICS.value


def parse_track_kind(value: object, path: str) -> TrackKind:
    """Decode a Track kind token, rejecting retired and unknown tokens."""

    token = _string(value, path)
    if token not in {
        TrackKind.MEDIA.value,
        TrackKind.CAPTION.value,
        TrackKind.GRAPHICS.value,
    }:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Track kind must be media, caption or graphics",
            path=path,
            details={"value": token},
        )
    return TrackKind(token)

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
        "caption",
        "graphics",
        "items",
    }
)
TIMELINE_DOCUMENT_FIELDS = frozenset(
    {"id", "name", "metadata", "tracks", "transitions"}
)
TRANSITION_DOCUMENT_FIELDS = frozenset(
    {
        "id",
        "kind",
        "track_id",
        "left_clip_id",
        "right_clip_id",
        "duration_frames",
        "alignment",
        "offset_frames",
        "color",
    }
)
COLOR_DOCUMENT_FIELDS = frozenset({"red", "green", "blue"})


def track_document(track: Track) -> dict[str, JSONValue]:
    """Encode one ``Track`` as a closed v0.9 ``tracks[]`` document."""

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
        "caption": (
            None if track.caption is None else caption_document(track.caption)
        ),
        "graphics": (
            None
            if track.graphics is None
            else graphics_document(track.graphics)
        ),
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

    caption_value = _required(data, "caption", f"{path}.caption")
    caption: CaptionTrack | None = (
        None
        if caption_value is None
        else parse_caption(caption_value, f"{path}.caption")
    )

    graphics_value = _required(data, "graphics", f"{path}.graphics")
    graphics: GraphicsTrack | None = (
        None
        if graphics_value is None
        else parse_graphics(graphics_value, f"{path}.graphics")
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
            caption=caption,
            graphics=graphics,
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


def transition_document(transition: Transition) -> dict[str, JSONValue]:
    """Encode one closed Timeline-owned transition document."""

    if not isinstance(transition, Transition):
        raise TypeError("transition_document requires a Transition")
    color: dict[str, JSONValue] | None = (
        None if transition.color is None else transition.color.to_document()
    )
    return {
        "id": transition.id,
        "kind": transition.kind.value,
        "track_id": transition.track_id,
        "left_clip_id": transition.left_clip_id,
        "right_clip_id": transition.right_clip_id,
        "duration_frames": transition.duration_frames,
        "alignment": transition.alignment.value,
        **({"offset_frames": transition.offset_frames}
           if transition.offset_frames else {}),
        "color": color,
    }


def _parse_color(value: object, path: str) -> TransitionColor | None:
    if value is None:
        return None
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(COLOR_DOCUMENT_FIELDS))
    channels = []
    for field_name in ("red", "green", "blue"):
        raw = _required(data, field_name, f"{path}.{field_name}")
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise ProjectFormatError(
                ProjectFormatErrorCode.INVALID_FIELD,
                "Transition color channel must be an integer",
                path=f"{path}.{field_name}",
                details={"value_type": type(raw).__name__},
            )
        channels.append(raw)
    try:
        return TransitionColor(*channels)
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_transition(value: object, path: str) -> Transition:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(TRANSITION_DOCUMENT_FIELDS))
    kind_text = _string(
        _required(data, "kind", f"{path}.kind"), f"{path}.kind"
    )
    alignment_text = _string(
        _required(data, "alignment", f"{path}.alignment"),
        f"{path}.alignment",
    )
    try:
        kind = TransitionKind(kind_text)
    except ValueError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Transition kind is not a controlled token",
            path=f"{path}.kind",
            details={"value": kind_text},
        ) from error
    try:
        alignment = TransitionAlignment(alignment_text)
    except ValueError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Transition alignment is not a controlled token",
            path=f"{path}.alignment",
            details={"value": alignment_text},
        ) from error
    right_value = _required(data, "right_clip_id", f"{path}.right_clip_id")
    duration_value = _required(
        data, "duration_frames", f"{path}.duration_frames"
    )
    if isinstance(duration_value, bool) or not isinstance(duration_value, int):
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Transition duration_frames must be an integer",
            path=f"{path}.duration_frames",
            details={"value_type": type(duration_value).__name__},
        )
    try:
        return Transition(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            kind=kind,
            track_id=_string(
                _required(data, "track_id", f"{path}.track_id"),
                f"{path}.track_id",
            ),
            left_clip_id=_string(
                _required(data, "left_clip_id", f"{path}.left_clip_id"),
                f"{path}.left_clip_id",
            ),
            right_clip_id=(
                None
                if right_value is None
                else _string(right_value, f"{path}.right_clip_id")
            ),
            duration_frames=duration_value,
            alignment=alignment,
            offset_frames=data.get("offset_frames", 0),
            color=_parse_color(
                _required(data, "color", f"{path}.color"),
                f"{path}.color",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def timeline_document(timeline: Timeline) -> dict[str, JSONValue]:
    """Encode one ``Timeline`` as a closed v0.9 ``timeline`` document."""

    if not isinstance(timeline, Timeline):
        raise TypeError("timeline_document requires a Timeline")
    return {
        "id": timeline.id,
        "name": timeline.name,
        "metadata": _metadata_document(timeline.metadata),
        "tracks": [track_document(track) for track in timeline.tracks],
        "transitions": [
            transition_document(transition)
            for transition in timeline.transitions
        ],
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

    transitions: list[Transition] = []
    for index, transition in enumerate(
        _array(
            _required(data, "transitions", f"{path}.transitions"),
            f"{path}.transitions",
        )
    ):
        transitions.append(
            _parse_transition(
                transition,
                f"{path}.transitions[{index}]",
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
            transitions=transitions,
        )
    except CoreError as error:
        raise _format_from_core(error) from error
