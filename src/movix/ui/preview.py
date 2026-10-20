from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from movix.core import (
    ClipBlendMode,
    ClipColorAdjustments,
    ClipEffect,
    ClipTransform,
    ContainerStreamBinding,
    EntityId,
    LocalSemanticMediaTarget,
    ProgramCanvas,
    Time,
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
        if self.transition_group is None and (
            self.mix_weight != Fraction(1) or self.fade_color is not None
        ):
            raise ValueError(
                "transition parameters require a transition_group"
            )


@dataclass(frozen=True, slots=True)
class PreviewRequest:
    """One authoritative Program Preview frame demand.

    It carries the complete ordered (bottom-to-top) layer stack for one Program
    time.  A partial completion never produces a frame; the decoder session is
    reused by the physical source identity of each layer, while the composed
    frame is keyed by this whole value.
    """

    generation: int
    timeline_id: EntityId
    timeline_time: Time
    canvas: ProgramCanvas
    layers: tuple[PreviewLayerRequest, ...]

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
        if not self.layers:
            raise ValueError("a frame request must carry at least one layer")
        if any(
            not isinstance(layer, PreviewLayerRequest) for layer in self.layers
        ):
            raise TypeError("layers must contain PreviewLayerRequest values")

    @property
    def top_layer(self) -> PreviewLayerRequest:
        """The topmost layer; presentation metadata for the composite frame."""

        return self.layers[-1]

    @property
    def clip_id(self) -> EntityId:
        """Top-layer Clip identity used for frame presentation/labelling."""

        return self.layers[-1].clip_id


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
    "PreviewError",
    "PreviewErrorKind",
    "PreviewFrame",
    "PreviewLayerRequest",
    "PreviewRequest",
    "PreviewState",
    "PreviewStatus",
]
