from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from movix.core import (
    CaptionLanguage,
    CaptionStyle,
    ClipBlendMode,
    ClipColorAdjustments,
    ClipEffect,
    ClipTransform,
    ContainerStreamBinding,
    EntityId,
    AnimationStickerObject,
    GraphicObject,
    GraphicsItem,
    LocalSemanticMediaTarget,
    LowerThirdObject,
    ProgramCanvas,
    TitleObject,
    Time,
    TimeRange,
    TransitionColor,
    VideoDisplayTransform,
)


class PreviewStatus(str, Enum):
    LOADING = "loading"
    FRAME = "frame"
    GAP = "gap"
    OUTSIDE = "outside"
    ERROR = "error"
    CLOSED = "closed"


class PreviewErrorKind(str, Enum):
    CORE = "core"
    MEDIA = "media"


@dataclass(frozen=True, slots=True)
class PreviewCreativeLut:
    """One verified creative LUT grid bound to a Program Preview layer.

    This is the pure UI-side projection of an already resolved
    ``movix.media`` creative LUT: the grid edge, the exact intensity and the
    packed little-endian ``f32`` RGB grid in ``.cube`` order. It carries no
    library, path or parse state, so a Preview demand can never re-resolve or
    substitute the applied content.
    """

    lut_id: str
    size: int
    intensity: Fraction
    data: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.lut_id, str) or not self.lut_id:
            raise ValueError("lut_id must be a non-empty content identity")
        if isinstance(self.size, bool) or not isinstance(self.size, int):
            raise ValueError("size must be an integer")
        if not 2 <= self.size <= 65:
            raise ValueError("size must be inside the supported grid range")
        if isinstance(self.intensity, bool) or not isinstance(
            self.intensity, Fraction
        ):
            raise TypeError("intensity must be an exact Fraction")
        if not 0 <= self.intensity <= 1:
            raise ValueError("intensity must stay within [0, 1]")
        if not isinstance(self.data, bytes):
            raise TypeError("data must be bytes")
        if len(self.data) != self.size**3 * 3 * 4:
            raise ValueError("data must cover the whole RGB grid")


@dataclass(frozen=True, slots=True)
class PreviewLayerRequest:
    """One ordered layer of an authoritative Program Preview frame.

    Every value is the exact Program/Program-execution-window value for that
    layer: the Program contribution identity, the physical source binding and
    per-asset observation revision, the exact sample demand, the Core display
    transform, the admitted source pixel aspect and the Clip-owned static
    compositing parameters.  This is a pure-value projection; it never scans
    Track/Clip or re-derives contributions and never selects/re-orders layers.
    """

    track_id: EntityId
    clip_id: EntityId
    element_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    media_target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding | None
    source_revision: int
    source_time: Time
    sample_time: Time
    source_frame: int | None
    display_transform: VideoDisplayTransform
    transform: ClipTransform
    opacity: Fraction
    blend_mode: ClipBlendMode
    window_sample: object
    source_pixel_aspect_ratio: Fraction | None = None
    transition_group: int | None = None
    mix_weight: Fraction = Fraction(1)
    fade_color: TransitionColor | None = None
    effects: tuple[ClipEffect, ...] = ()
    color: ClipColorAdjustments = ClipColorAdjustments()
    lut: PreviewCreativeLut | None = None

    def __post_init__(self) -> None:
        for name in ("track_id", "clip_id", "element_id", "asset_id", "stream_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty EntityId")
        if not isinstance(self.media_target, LocalSemanticMediaTarget):
            raise TypeError("media_target must be a LocalSemanticMediaTarget")
        if self.binding is not None and not isinstance(
            self.binding, ContainerStreamBinding
        ):
            raise TypeError("binding must be a ContainerStreamBinding or None")
        if (
            isinstance(self.source_revision, bool)
            or not isinstance(self.source_revision, int)
            or self.source_revision < 0
        ):
            raise ValueError(
                "source_revision must be a non-bool non-negative integer"
            )
        if not isinstance(self.source_time, Time):
            raise TypeError("source_time must be a Time")
        if not isinstance(self.sample_time, Time):
            raise TypeError("sample_time must be a Time")
        if self.source_frame is not None and (
            isinstance(self.source_frame, bool)
            or not isinstance(self.source_frame, int)
            or self.source_frame < 0
        ):
            raise ValueError(
                "source_frame must be a non-bool non-negative integer or None"
            )
        if not isinstance(self.display_transform, VideoDisplayTransform):
            raise TypeError("display_transform must be a VideoDisplayTransform")
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("transform must be a ClipTransform")
        if (
            not isinstance(self.opacity, Fraction)
            or isinstance(self.opacity, bool)
            or self.opacity < 0
            or self.opacity > 1
        ):
            raise ValueError("opacity must be an exact Fraction within [0, 1]")
        if not isinstance(self.blend_mode, ClipBlendMode):
            raise ValueError("blend_mode must be a supported ClipBlendMode")
        if self.source_pixel_aspect_ratio is not None and (
            not isinstance(self.source_pixel_aspect_ratio, Fraction)
            or self.source_pixel_aspect_ratio <= 0
        ):
            raise ValueError(
                "source_pixel_aspect_ratio must be a positive Fraction or None"
            )
        if self.transition_group is not None and (
            isinstance(self.transition_group, bool)
            or not isinstance(self.transition_group, int)
            or self.transition_group < 0
        ):
            raise ValueError(
                "transition_group must be a non-negative integer or None"
            )
        if (
            not isinstance(self.mix_weight, Fraction)
            or isinstance(self.mix_weight, bool)
            or not 0 <= self.mix_weight <= 1
        ):
            raise ValueError("mix_weight must be an exact Fraction within [0, 1]")
        if self.fade_color is not None and not isinstance(
            self.fade_color, TransitionColor
        ):
            raise TypeError("fade_color must be a TransitionColor or None")
        if not isinstance(self.effects, tuple) or any(
            not isinstance(effect, ClipEffect) or not effect.enabled
            for effect in self.effects
        ):
            raise TypeError(
                "effects must be a tuple of enabled ClipEffect values"
            )
        if self.lut is not None and not isinstance(
            self.lut, PreviewCreativeLut
        ):
            raise TypeError("lut must be a PreviewCreativeLut or None")
        if self.transition_group is None and (
            self.mix_weight != Fraction(1) or self.fade_color is not None
        ):
            raise ValueError(
                "transition parameters require a transition_group"
            )


@dataclass(frozen=True, slots=True)
class PreviewCaptionRequest:
    """The main Caption Track cue visible over one Program Preview frame.

    Every value is the exact ``movix.program.ProgramCaptionLayer`` value the
    Program execution window resolved for this frame: the owning Track and cue
    identity, the language, the cue text, the Core-owned unified
    ``CaptionStyle`` and the exact cue range.  It carries no glyph, layout or
    pixel result, so the one shared native caption stage stays the only owner
    of caption pixels.

    ``fallback_allowed`` is the reliability policy of this demand only: it
    authorizes the restricted monitor route (a substituted font family and/or a
    system fallback face) when the requested face cannot paint this cue.  It
    never becomes a second reliable render route; a restricted paint is always
    reported back with the frame.
    """

    track_id: EntityId
    cue_id: EntityId
    language: CaptionLanguage
    text: str
    style: CaptionStyle
    timeline_range: TimeRange
    frame_time: Time
    fallback_allowed: bool = True

    def __post_init__(self) -> None:
        for name in ("track_id", "cue_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty EntityId")
        if not isinstance(self.language, CaptionLanguage):
            raise TypeError("language must be a CaptionLanguage")
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("caption text must be a non-empty string")
        if not isinstance(self.style, CaptionStyle):
            raise TypeError("style must be a CaptionStyle")
        if not isinstance(self.timeline_range, TimeRange):
            raise TypeError("timeline_range must be a TimeRange")
        if not isinstance(self.frame_time, Time):
            raise TypeError("frame_time must be a Time")
        if not isinstance(self.fallback_allowed, bool):
            raise TypeError("fallback_allowed must be a boolean")


@dataclass(frozen=True, slots=True)
class PreviewStickerRaster:
    """One already-rendered animation sticker frame for this monitor frame.

    A pure projection DTO: ``rgba`` is straight-alpha RGBA bytes produced by the
    single ``movix.media`` animation entry, and the source composition size is
    kept so the shared graphics stage can preserve the resource aspect ratio.
    No placement, opacity or Fade is resolved here.
    """

    width: int
    height: int
    rgba: bytes
    source_width: int
    source_height: int

    def __post_init__(self) -> None:
        for name, value in (
            ("width", self.width),
            ("height", self.height),
            ("source_width", self.source_width),
            ("source_height", self.source_height),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if not isinstance(self.rgba, bytes):
            raise TypeError("rgba must be bytes")
        if len(self.rgba) != self.width * self.height * 4:
            raise ValueError("rgba must be tightly packed RGBA")


@dataclass(frozen=True, slots=True)
class PreviewGraphicsObject:
    """One Title/Lower Third/Graphic object visible over one Program frame.

    Every value comes from the exact ``movix.program.ProgramGraphicsLayer``
    value the Program execution window resolved for this frame: the owning Track
    and object identity, the Core-owned object value with its own Fade, the
    Fade alpha already resolved for this frame by the one Core policy, and the
    per-character reveal elapsed time (``None`` when the object owns no text
    animation).  It carries no glyph, layout or pixel result, so the shared
    native graphics stage stays the only owner of graphics pixels.
    """

    track_id: EntityId
    object_id: EntityId
    graphic: GraphicsItem
    opacity: Fraction
    reveal_elapsed: Time | None = None
    fallback_allowed: bool = True
    sticker: PreviewStickerRaster | None = None
    sticker_failure: str = ""

    def __post_init__(self) -> None:
        for name in ("track_id", "object_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty EntityId")
        if not isinstance(
            self.graphic,
            (
                TitleObject,
                LowerThirdObject,
                GraphicObject,
                AnimationStickerObject,
            ),
        ):
            raise TypeError(
                "graphic must be a Title/Lower Third/Graphic/AnimationSticker "
                "value"
            )
        if isinstance(self.graphic, AnimationStickerObject):
            if not isinstance(self.sticker, PreviewStickerRaster):
                if not self.sticker_failure:
                    raise ValueError(
                        "an animation sticker requires a raster or a typed "
                        "failure reason"
                    )
            elif self.sticker_failure:
                raise ValueError(
                    "a rendered sticker must not carry a failure reason"
                )
        elif self.sticker is not None or self.sticker_failure:
            raise ValueError(
                "only an animation sticker carries a raster or failure reason"
            )
        if isinstance(self.opacity, bool) or not isinstance(
            self.opacity, Fraction
        ):
            raise TypeError("opacity must be an exact Fraction")
        if not (Fraction(0) <= self.opacity <= Fraction(1)):
            raise ValueError("opacity must stay inside 0..1")
        if self.reveal_elapsed is not None and not isinstance(
            self.reveal_elapsed, Time
        ):
            raise TypeError("reveal_elapsed must be a Time or None")
        if not isinstance(self.fallback_allowed, bool):
            raise TypeError("fallback_allowed must be a boolean")


@dataclass(frozen=True, slots=True)
class PreviewRequest:
    """One authoritative Program Preview frame demand.

    It carries the complete ordered (bottom-to-top) layer stack for one Program
    time.  A partial completion never produces a frame; the decoder session is
    reused by the physical source identity of each layer, while the composed
    frame is keyed by this whole value.

    ``caption`` is the zero-or-one main-Caption-Track cue visible over the same
    Program frame, or ``None`` when no cue is visible.  It never becomes a
    layer: captions are painted over the composited Program raster by the
    shared native caption stage, exactly as Export burns them in.

    ``graphics`` is the ordered (bottom-to-top) set of Title/Graphics objects
    visible over the same Program frame, or an empty tuple.  They never become
    layers either: the shared graphics stage paints them over the composited
    Program raster in Track order, before the main Caption Track, exactly as
    Export burns them in.

    A demand carries at least one video layer, or no layer at all with a caption
    and/or graphics objects.  The second form is the Program canvas frame: the
    shared compositor produces the canonical black canvas of ``canvas``, the
    shared graphics stage paints the objects in Track order and the shared
    caption stage paints the cue on top, with no video source, no media
    admission and no decoder involved.  A demand without any of the three is not
    a frame and stays rejected.

    ``raster_scale`` is the derived preview raster tier of this demand: ``1``
    is the canonical Program canvas raster, ``1/2`` renders ``width/2 x
    height/2``.  It is an execution parameter only; ``canvas``, every layer
    value and every time stay the exact Program truth, and the scale is part of
    the demand identity so a frame composed at another tier can never satisfy
    it.
    """

    generation: int
    timeline_id: EntityId
    timeline_time: Time
    canvas: ProgramCanvas
    layers: tuple[PreviewLayerRequest, ...]
    caption: PreviewCaptionRequest | None = None
    graphics: tuple[PreviewGraphicsObject, ...] = ()
    raster_scale: Fraction = Fraction(1)
    # A continuous scrub may accept a nearby decoded source frame as a temporary
    # picture when the exact sample is not available inside the interaction
    # budget. The flag is part of the demand identity and never set on a paused,
    # stepped, released or playing demand, whose final picture must be exact.
    approximate_scrub: bool = False

    def __post_init__(self) -> None:
        if (
            isinstance(self.generation, bool)
            or not isinstance(self.generation, int)
            or self.generation < 0
        ):
            raise ValueError("generation must be a non-bool non-negative integer")
        if not isinstance(self.timeline_id, str) or not self.timeline_id:
            raise ValueError("timeline_id must be a non-empty EntityId")
        if not isinstance(self.timeline_time, Time):
            raise TypeError("timeline_time must be a Time")
        if not isinstance(self.canvas, ProgramCanvas):
            raise TypeError("canvas must be a ProgramCanvas")
        if not isinstance(self.layers, tuple):
            raise TypeError("layers must be a tuple")
        if any(
            not isinstance(layer, PreviewLayerRequest) for layer in self.layers
        ):
            raise TypeError("layers must contain PreviewLayerRequest values")
        if self.caption is not None and not isinstance(
            self.caption, PreviewCaptionRequest
        ):
            raise TypeError("caption must be a PreviewCaptionRequest or None")
        if not isinstance(self.graphics, tuple) or any(
            not isinstance(value, PreviewGraphicsObject)
            for value in self.graphics
        ):
            raise TypeError(
                "graphics must contain PreviewGraphicsObject values"
            )
        if not isinstance(self.raster_scale, Fraction) or isinstance(
            self.raster_scale, bool
        ):
            raise TypeError("raster_scale must be an exact Fraction")
        if not Fraction(0) < self.raster_scale <= Fraction(1):
            raise ValueError("raster_scale must stay inside (0, 1]")
        if not isinstance(self.approximate_scrub, bool):
            raise TypeError("approximate_scrub must be a bool")
        if not self.layers and self.caption is None and not self.graphics:
            raise ValueError(
                "a frame request must carry at least one layer, a caption or "
                "graphics objects"
            )

    @property
    def has_video_layers(self) -> bool:
        """True when this demand decodes at least one video layer."""

        return bool(self.layers)

    @property
    def presentation_id(self) -> EntityId:
        """Identity of the displayed subject: the top Clip or the canvas.

        A real layer stack is presented as its top Clip; a caption-only frame is
        presented by the Program canvas of its own Timeline, never by an
        invented Clip identity.
        """

        if self.layers:
            return self.layers[-1].clip_id
        return self.timeline_id

    @property
    def top_layer(self) -> PreviewLayerRequest:
        """The topmost layer; presentation metadata for the composite frame."""

        return self.layers[-1]

    @property
    def clip_id(self) -> EntityId:
        """Top-layer Clip identity used for frame presentation/labelling."""

        return self.presentation_id


@dataclass(frozen=True, slots=True)
class PreviewFrame:
    generation: int
    clip_id: EntityId
    label: str


@dataclass(frozen=True, slots=True)
class PreviewError:
    generation: int
    kind: PreviewErrorKind
    code: str
    message: str
    clip_id: EntityId | None = None


@dataclass(frozen=True, slots=True)
class PreviewState:
    generation: int
    playhead: Time
    is_playing: bool
    status: PreviewStatus
    request: PreviewRequest | None
    frame: PreviewFrame | None
    error: PreviewError | None


__all__ = [
    "PreviewCaptionRequest",
    "PreviewGraphicsObject",
    "PreviewStickerRaster",
    "PreviewError",
    "PreviewErrorKind",
    "PreviewFrame",
    "PreviewLayerRequest",
    "PreviewRequest",
    "PreviewState",
    "PreviewStatus",
]
