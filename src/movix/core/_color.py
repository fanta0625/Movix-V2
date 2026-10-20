"""Clip-owned grading, input color interpretation and Program color intent.

Owner: movix.core. This module owns the exact persistent values that make the
first-generation SDR / BT.709 color model explicit:

* ClipColorAdjustments - the five static, Clip-owned grading parameters
  (exposure, contrast, manual temperature, manual tint, saturation), all exact
  Fraction values with documented neutral defaults and closed legal ranges;
* VideoColorInterpretation - the persistent, per-Asset-Stream decision that
  says how one video Stream enters the unified Program color target. It records
  the interpreted primaries / transfer / matrix / range, whether the meaning was
  derived from complete metadata or explicitly confirmed by the user, which
  fields were confirmed, and the physical media revision bound to the decision;
* ProgramColorIntent - the unified Program target. The first generation
  supports exactly one intent: SDR, BT.709 primaries, BT.709 transfer, BT.709
  matrix, limited-range delivery.

Nothing here performs a color conversion, samples a pixel, touches Qt/PyAV or
guesses a value. Physical normalization and grading belong to the shared native
compositor; this module only owns the exact, auditable intent.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from ._types import EntityId
from ._validation import validate_entity_id
from .errors import CoreError, ErrorCode

__all__ = (
    "CLIP_COLOR_CONTRAST_MAX",
    "CLIP_COLOR_EXPOSURE_MAX_STOPS",
    "CLIP_COLOR_SATURATION_MAX",
    "CLIP_COLOR_TEMPERATURE_MAX_KELVIN",
    "CLIP_COLOR_TEMPERATURE_MIN_KELVIN",
    "CLIP_COLOR_TINT_MAX",
    "ClipColorAdjustments",
    "ColorInterpretationOrigin",
    "ColorMatrix",
    "ColorMetadataField",
    "ColorPrimaries",
    "ColorRange",
    "ColorTransfer",
    "ProgramColorIntent",
    "VideoColorInterpretation",
)

CLIP_COLOR_EXPOSURE_MAX_STOPS = Fraction(5)
CLIP_COLOR_CONTRAST_MAX = Fraction(2)
CLIP_COLOR_SATURATION_MAX = Fraction(2)
CLIP_COLOR_TEMPERATURE_MIN_KELVIN = Fraction(2000)
CLIP_COLOR_TEMPERATURE_MAX_KELVIN = Fraction(10000)
CLIP_COLOR_TINT_MAX = Fraction(100)


class ColorPrimaries(str, Enum):
    """Closed primaries token; the first generation supports BT.709 only."""

    BT709 = "bt709"


class ColorTransfer(str, Enum):
    """Closed transfer-function token; the first generation supports BT.709."""

    BT709 = "bt709"


class ColorMatrix(str, Enum):
    """Closed YUV matrix token; the first generation supports BT.709."""

    BT709 = "bt709"


class ColorRange(str, Enum):
    """Closed code-value range of the SDR source."""

    LIMITED = "limited"
    FULL = "full"


class ColorMetadataField(str, Enum):
    """One addressable color metadata field of a video Stream."""

    PRIMARIES = "primaries"
    TRANSFER = "transfer"
    MATRIX = "matrix"
    RANGE = "range"


class ColorInterpretationOrigin(str, Enum):
    """How a persistent input interpretation came into existence."""

    DERIVED = "derived"
    CONFIRMED = "confirmed"


def _color_error(
    field_name: str,
    message: str,
    value: object,
    *,
    reason: str = "invalid_clip_color",
    entity_id: EntityId | None = None,
) -> None:
    raise CoreError(
        ErrorCode.INVALID_CLIP,
        message,
        entity_id=entity_id,
        path=f"color.{field_name}",
        details={"reason": reason, field_name: repr(value)},
    )


def _fraction(
    value: object,
    *,
    field_name: str,
    reason: str = "invalid_clip_color",
    entity_id: EntityId | None = None,
) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, Fraction):
        _color_error(
            field_name,
            f"{field_name} must be an exact Fraction",
            value,
            reason=reason,
            entity_id=entity_id,
        )
    return value


def _bounded(
    value: object,
    *,
    field_name: str,
    minimum: Fraction,
    maximum: Fraction,
    reason: str = "invalid_clip_color",
    entity_id: EntityId | None = None,
) -> Fraction:
    resolved = _fraction(
        value,
        field_name=field_name,
        reason=reason,
        entity_id=entity_id,
    )
    if resolved < minimum or resolved > maximum:
        _color_error(
            field_name,
            f"{field_name} is outside the supported range",
            resolved,
            reason=reason,
            entity_id=entity_id,
        )
    return resolved


@dataclass(frozen=True, slots=True)
class ClipColorAdjustments:
    """The five static, Clip-owned basic grading parameters.

    Units and neutral values (Color Contract section 3):

    * exposure_stops: stops of linear-light gain, [-5, 5], neutral 0;
    * contrast: unit-less contrast around 18 percent linear grey, [0, 2],
      neutral 1;
    * temperature_kelvin: manual white-balance target in Kelvin,
      [2000, 10000], neutral 6500 (D65);
    * tint: manual green/magenta offset in [-100, 100], neutral 0;
    * saturation: unit-less saturation multiplier, [0, 2], neutral 1.

    All values are exact Fractions; floats, booleans and out-of-range values
    are rejected here, before any Project mutation can persist them. A neutral
    value is the documented identity; the physical formula lives in the shared
    native compositor and is owned by the Color Contract.
    """

    exposure_stops: Fraction = Fraction(0)
    contrast: Fraction = Fraction(1)
    temperature_kelvin: Fraction = Fraction(6500)
    tint: Fraction = Fraction(0)
    saturation: Fraction = Fraction(1)

    def __post_init__(self) -> None:
        _bounded(
            self.exposure_stops,
            field_name="exposure_stops",
            minimum=-CLIP_COLOR_EXPOSURE_MAX_STOPS,
            maximum=CLIP_COLOR_EXPOSURE_MAX_STOPS,
        )
        _bounded(
            self.contrast,
            field_name="contrast",
            minimum=Fraction(0),
            maximum=CLIP_COLOR_CONTRAST_MAX,
        )
        _bounded(
            self.temperature_kelvin,
            field_name="temperature_kelvin",
            minimum=CLIP_COLOR_TEMPERATURE_MIN_KELVIN,
            maximum=CLIP_COLOR_TEMPERATURE_MAX_KELVIN,
        )
        _bounded(
            self.tint,
            field_name="tint",
            minimum=-CLIP_COLOR_TINT_MAX,
            maximum=CLIP_COLOR_TINT_MAX,
        )
        _bounded(
            self.saturation,
            field_name="saturation",
            minimum=Fraction(0),
            maximum=CLIP_COLOR_SATURATION_MAX,
        )

    @property
    def is_neutral(self) -> bool:
        """Whether every parameter equals its documented neutral value."""

        return self == ClipColorAdjustments()

@dataclass(frozen=True, slots=True)
class VideoColorInterpretation:
    """One persistent input color interpretation for one video Stream.

    asset_id / stream_id bind the decision to exactly one persistent video
    Stream. primaries / transfer / matrix / range are the interpreted facts.
    origin says whether the facts were derived from complete metadata or
    explicitly confirmed by the user; confirmed_fields lists the fields the user
    had to confirm for missing metadata and is empty for a derived
    interpretation. The size / modified-time fingerprint binds the decision to
    the observed physical media revision, so a changed file cannot silently keep
    the old interpretation.
    """

    asset_id: EntityId
    stream_id: EntityId
    primaries: ColorPrimaries = ColorPrimaries.BT709
    transfer: ColorTransfer = ColorTransfer.BT709
    matrix: ColorMatrix = ColorMatrix.BT709
    range: ColorRange = ColorRange.LIMITED
    origin: ColorInterpretationOrigin = ColorInterpretationOrigin.DERIVED
    confirmed_fields: tuple[ColorMetadataField, ...] = ()
    source_size_bytes: int = 0
    source_modified_time_ns: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "asset_id", validate_entity_id(self.asset_id))
        object.__setattr__(self, "stream_id", validate_entity_id(self.stream_id))
        for field_name, expected in (
            ("primaries", ColorPrimaries),
            ("transfer", ColorTransfer),
            ("matrix", ColorMatrix),
            ("range", ColorRange),
            ("origin", ColorInterpretationOrigin),
        ):
            value = getattr(self, field_name)
            if not isinstance(value, expected):
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    f"video color interpretation {field_name} must be a closed "
                    f"{expected.__name__}",
                    entity_id=self.stream_id,
                    path=f"color.{field_name}",
                    details={"reason": "invalid_video_color_interpretation"},
                )
        try:
            fields = tuple(self.confirmed_fields)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "confirmed_fields must be a sequence",
                entity_id=self.stream_id,
                path="color.confirmed_fields",
                details={"reason": "invalid_video_color_interpretation"},
            ) from error
        if any(not isinstance(value, ColorMetadataField) for value in fields):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "confirmed_fields must contain ColorMetadataField values",
                entity_id=self.stream_id,
                path="color.confirmed_fields",
                details={"reason": "invalid_video_color_interpretation"},
            )
        if len(set(fields)) != len(fields):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "confirmed_fields must be unique",
                entity_id=self.stream_id,
                path="color.confirmed_fields",
                details={"reason": "invalid_video_color_interpretation"},
            )
        if self.origin is ColorInterpretationOrigin.DERIVED and fields:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "a derived interpretation cannot carry confirmed fields",
                entity_id=self.stream_id,
                path="color.confirmed_fields",
                details={"reason": "invalid_video_color_interpretation"},
            )
        if self.origin is ColorInterpretationOrigin.CONFIRMED and not fields:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "a confirmed interpretation must name the confirmed fields",
                entity_id=self.stream_id,
                path="color.confirmed_fields",
                details={"reason": "invalid_video_color_interpretation"},
            )
        for field_name in ("source_size_bytes", "source_modified_time_ns"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    f"{field_name} must be a non-negative integer",
                    entity_id=self.stream_id,
                    path=f"color.{field_name}",
                    details={"reason": "invalid_video_color_interpretation"},
                )
        object.__setattr__(
            self,
            "confirmed_fields",
            tuple(sorted(fields, key=lambda item: item.value)),
        )


@dataclass(frozen=True, slots=True)
class ProgramColorIntent:
    """The unified, persistent Program color target.

    The first generation has exactly one supported target: SDR, BT.709
    primaries, BT.709 transfer, BT.709 matrix and limited-range delivery. The
    value is persisted so Preview, Export and the Workspace read the same
    Program truth instead of each choosing a default.
    """

    primaries: ColorPrimaries = ColorPrimaries.BT709
    transfer: ColorTransfer = ColorTransfer.BT709
    matrix: ColorMatrix = ColorMatrix.BT709
    output_range: ColorRange = ColorRange.LIMITED

    def __post_init__(self) -> None:
        for field_name, expected in (
            ("primaries", ColorPrimaries),
            ("transfer", ColorTransfer),
            ("matrix", ColorMatrix),
            ("output_range", ColorRange),
        ):
            if not isinstance(getattr(self, field_name), expected):
                raise CoreError(
                    ErrorCode.INVALID_PROJECT,
                    f"program color intent {field_name} must be a closed "
                    f"{expected.__name__}",
                    path=f"program_settings.color_intent.{field_name}",
                    details={"reason": "invalid_program_color_intent"},
                )
        if self.output_range is not ColorRange.LIMITED:
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "first-generation Program color intent delivers limited range",
                path="program_settings.color_intent.output_range",
                details={"reason": "invalid_program_color_intent"},
            )

    @property
    def is_first_generation(self) -> bool:
        """Whether this is the one supported first-generation target."""

        return self == ProgramColorIntent()
