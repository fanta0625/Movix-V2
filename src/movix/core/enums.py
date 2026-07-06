from enum import Enum


class StreamKind(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"


class TrackKind(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"
    SUBTITLE = "subtitle"


class ConformPolicy(str, Enum):
    NONE = "none"
    NEAREST_FRAME = "nearest_frame"

