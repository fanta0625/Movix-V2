from __future__ import annotations

from enum import Enum
from typing import Mapping

from ._types import EntityId, JSONValue


class ErrorCode(str, Enum):
    DUPLICATE_ID = "duplicate_id"
    INVALID_ID = "invalid_id"
    ENTITY_NOT_FOUND = "entity_not_found"
    INVALID_TIME = "invalid_time"
    INVALID_TIME_RANGE = "invalid_time_range"
    INVALID_PROJECT = "invalid_project"
    INVALID_ASSET = "invalid_asset"
    INVALID_MEDIA_BIN = "invalid_media_bin"
    INVALID_TIMELINE = "invalid_timeline"
    INVALID_TRACK = "invalid_track"
    INVALID_CLIP = "invalid_clip"
    INVALID_CAPTION = "invalid_caption"
    CAPTION_OVERLAP = "caption_overlap"
    INVALID_GRAPHICS = "invalid_graphics"
    INVALID_ANIMATION = "invalid_animation"
    GRAPHICS_OVERLAP = "graphics_overlap"
    SOURCE_OUT_OF_BOUNDS = "source_out_of_bounds"
    TRACK_TYPE_MISMATCH = "track_type_mismatch"
    CLIP_OVERLAP = "clip_overlap"
    FRAME_MISALIGNED = "frame_misaligned"
    CONFORM_REQUIRED = "conform_required"
    UNSUPPORTED_CONFORM = "unsupported_conform"
    ENTITY_IN_USE = "entity_in_use"
    INVALID_METADATA = "invalid_metadata"
    INVALID_OPERATION = "invalid_operation"
    UNSUPPORTED_OPERATION = "unsupported_operation"
    INVALID_TRACK_ORDER = "invalid_track_order"
    INVALID_STREAM_BINDING = "invalid_stream_binding"
    INVALID_AV_LINK = "invalid_av_link"
    LINKED_EDIT_REQUIRED = "linked_edit_required"
    TRACK_LOCKED = "track_locked"
    INVALID_CLIP_SPEED = "invalid_clip_speed"
    AUDIO_TIME_STRETCH_UNAVAILABLE = "audio_time_stretch_unavailable"


class CoreError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        entity_id: EntityId | None = None,
        path: str | None = None,
        details: Mapping[str, JSONValue] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.entity_id = entity_id
        self.path = path
        self.details = dict(details or {})
