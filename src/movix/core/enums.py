from enum import Enum


class StreamKind(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"


class VideoFrameRateMode(str, Enum):
    CONSTANT = "constant"
    VARIABLE = "variable"
    UNKNOWN = "unknown"


class TrackKind(str, Enum):
    """Content classification of a Track.

    ``MEDIA`` owns Clips built from Video/Audio elements (video-only,
    audio-only or mixed); ``CAPTION`` owns one Caption Track payload
    (language, unified style and non-overlapping cues) and never holds a Clip.
    The token values are the canonical persistent ``tracks[].kind`` tokens of
    Project JSON v0.11.
    """

    MEDIA = "media"
    CAPTION = "caption"
    GRAPHICS = "graphics"


class ElementKind(str, Enum):
    """Content kind of a composite ``Clip`` element (``OPEN-087``).

    This is a content classification, not a physical stream kind. It is
    intentionally distinct from :class:`StreamKind`, which keeps describing
    physical streams.

    The token values are the canonical persistent ``elements[].kind`` tokens
    of Project JSON v0.11. ``IMAGE`` is deliberately absent: the first release
    has no image stream, import path or consumer. ``SUBTITLE`` is absent too:
    captions are a Track-owned payload, not a Clip element.
    """

    VIDEO = "video"
    AUDIO = "audio"


class ConformPolicy(str, Enum):
    NONE = "none"
    NEAREST_FRAME = "nearest_frame"


class ClipBlendMode(str, Enum):
    """Closed blend-mode token of a Clip-owned ``ClipCompositing``.

    The first release has exactly four legal values: ``normal`` (source-over),
    ``multiply``, ``screen`` and ``overlay``. It is a closed token
    rather than a free string so an unknown, future or omitted blend mode is a
    typed construction/codec rejection, never a silent fallback to ``normal``.
    """

    NORMAL = "normal"
    MULTIPLY = "multiply"
    SCREEN = "screen"
    OVERLAY = "overlay"


class ClipEffectKind(str, Enum):
    """Closed effect-stack entry kind of a Clip.

    The delivered values are crop, blur, sharpen and chroma_key (the explicit
    non-AI green-screen key of FXK-UC-004). Transform, Opacity and blend mode
    are fixed Clip properties and are deliberately absent; an unknown or future
    kind is a typed construction and codec rejection, never a guess at the
    nearest built-in kind.
    """

    CROP = "crop"
    BLUR = "blur"
    SHARPEN = "sharpen"
    CHROMA_KEY = "chroma_key"


class EffectMaskShape(str, Enum):
    """Closed static mask shape of a blur/sharpen effect entry."""

    RECTANGLE = "rectangle"
    ELLIPSE = "ellipse"
