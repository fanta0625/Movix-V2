"""Title / Graphics command payloads and edit-request builders.

Owner: movix.app. One module builds the exact ProjectEditRequest for every
Title/Graphics intent so the Workspace Command Router stays the only writer and
every operation keeps one transaction boundary. Identity (new Track and object
ids) is allocated here, never derived from text, order or pixels.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from uuid import uuid4

from movix.core import (
    AnimationStickerObject,
    EntityId,
    GraphicObject,
    GraphicsFade,
    GraphicsItem,
    GraphicsShape,
    GraphicsShapeStyle,
    GraphicsTextAnimation,
    GraphicsTextBlock,
    GraphicsTextStyle,
    GraphicsColor,
    LowerThirdObject,
    Time,
    TimeRange,
    TitleObject,
)
from movix.editing import (
    AddGraphicsTrackEdit,
    DuplicateGraphicsObjectEdit,
    InsertGraphicsObjectsEdit,
    MoveGraphicsObjectEdit,
    ProjectEditOperation,
    ProjectEditRequest,
    ProjectEditVersion,
    RemoveGraphicsObjectsEdit,
    SetGraphicsFadeEdit,
    SetGraphicsObjectEdit,
    SetGraphicsTextAnimationEdit,
    SplitGraphicsObjectEdit,
    TrimGraphicsObjectEndEdit,
    TrimGraphicsObjectStartEdit,
)

__all__ = (
    "AddGraphicsObjectCommandPayload",
    "AddGraphicsTrackCommandPayload",
    "DuplicateGraphicsObjectCommandPayload",
    "MoveGraphicsObjectCommandPayload",
    "RemoveGraphicsObjectsCommandPayload",
    "SetGraphicsFadeCommandPayload",
    "SetGraphicsObjectCommandPayload",
    "SetGraphicsTextAnimationCommandPayload",
    "SplitGraphicsObjectCommandPayload",
    "TrimGraphicsObjectCommandPayload",
    "build_graphics_track_request",
    "build_graphics_object_request",
    "graphics_default_title",
    "graphics_default_lower_third",
    "graphics_default_graphic",
)

DEFAULT_GRAPHICS_DURATION_SECONDS = 5


def _uuid() -> str:
    return f"graphics-{uuid4().hex}"


def _require_id(value: object, field: str) -> EntityId:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty EntityId")
    return value


def _require_object_ids(value: object) -> tuple[EntityId, ...]:
    if not isinstance(value, tuple) or not value:
        raise ValueError("object_ids must be a non-empty tuple")
    for item in value:
        _require_id(item, "object_ids")
    if len(set(value)) != len(value):
        raise ValueError("object_ids must not repeat an id")
    return value


def graphics_default_title(
    *,
    font_family: str,
    text: str = "Title",
    x_fraction: Fraction = Fraction(1, 2),
    y_fraction: Fraction = Fraction(1, 2),
) -> TitleObject:
    """Return the documented default Title of one explicit font family.

    The Core value owns every default parameter; the app only chooses the
    identity and the program range.
    """

    return TitleObject(
        _uuid(),
        TimeRange(Time.zero(), Time.seconds(DEFAULT_GRAPHICS_DURATION_SECONDS)),
        GraphicsFade(),
        GraphicsTextBlock(
            text,
            GraphicsTextStyle.default(
                font_family=font_family,
                x_fraction=x_fraction,
                y_fraction=y_fraction,
            ),
        ),
        None,
    )


def graphics_default_lower_third(*, font_family: str) -> LowerThirdObject:
    """Return the documented default two-line Lower Third."""

    return LowerThirdObject(
        _uuid(),
        TimeRange(Time.zero(), Time.seconds(DEFAULT_GRAPHICS_DURATION_SECONDS)),
        GraphicsFade(),
        GraphicsTextBlock(
            "Name",
            GraphicsTextStyle.default(
                font_family=font_family,
                x_fraction=Fraction(1, 10),
                y_fraction=Fraction(4, 5),
            ),
        ),
        GraphicsTextBlock(
            "Title",
            GraphicsTextStyle.default(
                font_family=font_family,
                x_fraction=Fraction(1, 10),
                y_fraction=Fraction(9, 10),
            ),
        ),
        GraphicsShapeStyle(
            GraphicsShape.RECTANGLE,
            Fraction(1, 20),
            Fraction(7, 10),
            Fraction(1, 2),
            Fraction(1, 5),
            GraphicsColor(0, 0, 0, 180),
        ),
    )


def graphics_default_graphic(
    *,
    shape: GraphicsShape = GraphicsShape.RECTANGLE,
) -> GraphicObject:
    """Return the documented default static Graphic."""

    if shape is GraphicsShape.SOLID:
        style = GraphicsShapeStyle.solid(
            GraphicsColor(0, 0, 0, 255),
            Fraction(1, 2),
        )
    else:
        style = GraphicsShapeStyle(
            shape,
            Fraction(1, 4),
            Fraction(1, 4),
            Fraction(1, 2),
            Fraction(1, 2),
            GraphicsColor(255, 255, 255, 255),
            Fraction(1),
        )
    return GraphicObject(
        _uuid(),
        TimeRange(Time.zero(), Time.seconds(DEFAULT_GRAPHICS_DURATION_SECONDS)),
        GraphicsFade(),
        style,
    )


def _with_range(item: GraphicsItem, start: Time, duration: Time) -> GraphicsItem:
    return item.with_timeline_range(TimeRange(start, duration))


@dataclass(frozen=True, slots=True)
class AddGraphicsTrackCommandPayload:
    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty string")


@dataclass(frozen=True, slots=True)
class AddGraphicsObjectCommandPayload:
    """Create an object, optionally creating its Track in the same edit."""

    track_id: EntityId
    object: GraphicsItem
    start: Time
    duration: Time
    new_track_name: str | None = None

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        if self.new_track_name is not None:
            _require_id(self.new_track_name, "new_track_name")
        if not isinstance(
            self.object,
            (
                TitleObject,
                LowerThirdObject,
                GraphicObject,
                AnimationStickerObject,
            ),
        ):
            raise TypeError("object must be a graphics object value")
        if not isinstance(self.start, Time) or not isinstance(
            self.duration, Time
        ):
            raise TypeError("start and duration must be Time values")


@dataclass(frozen=True, slots=True)
class SetGraphicsObjectCommandPayload:
    """Replace one graphics object with the full edited value."""

    track_id: EntityId
    origin_id: EntityId
    object: GraphicsItem

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_id(self.origin_id, "origin_id")
        if not isinstance(
            self.object,
            (
                TitleObject,
                LowerThirdObject,
                GraphicObject,
                AnimationStickerObject,
            ),
        ):
            raise TypeError("object must be a graphics object value")


@dataclass(frozen=True, slots=True)
class SetGraphicsFadeCommandPayload:
    track_id: EntityId
    object_id: EntityId
    fade: GraphicsFade

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_id(self.object_id, "object_id")
        if not isinstance(self.fade, GraphicsFade):
            raise TypeError("fade must be a GraphicsFade")


@dataclass(frozen=True, slots=True)
class SetGraphicsTextAnimationCommandPayload:
    """Set or clear the per-character reveal of one text graphics object."""

    track_id: EntityId
    object_id: EntityId
    animation: GraphicsTextAnimation | None

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_id(self.object_id, "object_id")
        if self.animation is not None and not isinstance(
            self.animation, GraphicsTextAnimation
        ):
            raise TypeError(
                "animation must be a GraphicsTextAnimation or None"
            )


@dataclass(frozen=True, slots=True)
class MoveGraphicsObjectCommandPayload:
    track_id: EntityId
    object_id: EntityId
    at: Time

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_id(self.object_id, "object_id")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")


@dataclass(frozen=True, slots=True)
class TrimGraphicsObjectCommandPayload:
    """Trim one edge of one graphics object to an exact program time."""

    track_id: EntityId
    object_id: EntityId
    at: Time
    trim_start: bool

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_id(self.object_id, "object_id")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        if not isinstance(self.trim_start, bool):
            raise TypeError("trim_start must be a boolean")


@dataclass(frozen=True, slots=True)
class SplitGraphicsObjectCommandPayload:
    track_id: EntityId
    object_id: EntityId
    at: Time

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_id(self.object_id, "object_id")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")


@dataclass(frozen=True, slots=True)
class DuplicateGraphicsObjectCommandPayload:
    track_id: EntityId
    object_id: EntityId
    at: Time

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_id(self.object_id, "object_id")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")


@dataclass(frozen=True, slots=True)
class RemoveGraphicsObjectsCommandPayload:
    track_id: EntityId
    object_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        _require_id(self.track_id, "track_id")
        _require_object_ids(self.object_ids)


def _request(
    version: ProjectEditVersion,
    operation: ProjectEditOperation,
    name: str,
    impact: str,
) -> ProjectEditRequest:
    return ProjectEditRequest(
        expected=version,
        operations=(operation,),
        name=name,
        impact_summary=(impact,),
    )


def build_graphics_track_request(
    version: ProjectEditVersion,
    payload: object,
) -> ProjectEditRequest | str:
    """Build the one edit request for a Track-level Title/Graphics intent."""

    if isinstance(payload, AddGraphicsTrackCommandPayload):
        return _request(
            version,
            AddGraphicsTrackEdit(
                track_id=_uuid(),
                name=payload.name,
                objects=(),
            ),
            "Add Title/Graphics track",
            "graphics_track",
        )
    return "graphics_track_payload_invalid"


def build_graphics_object_request(
    version: ProjectEditVersion,
    payload: object,
) -> ProjectEditRequest | str:
    """Build the one edit request for an object-level Title/Graphics intent."""

    if isinstance(payload, AddGraphicsObjectCommandPayload):
        if payload.duration <= Time.zero():
            return "graphics_object_duration_invalid"
        if payload.start < Time.zero():
            return "graphics_object_start_invalid"
        item = _with_range(
            payload.object,
            payload.start,
            payload.duration,
        )
        operation = (
            InsertGraphicsObjectsEdit(payload.track_id, (item,))
            if payload.new_track_name is None
            else AddGraphicsTrackEdit(
                track_id=payload.track_id,
                name=payload.new_track_name,
                objects=(item,),
            )
        )
        return _request(
            version,
            operation,
            "Add graphics object",
            item.id,
        )
    if isinstance(payload, SetGraphicsObjectCommandPayload):
        if payload.object.id != payload.origin_id:
            return "graphics_object_identity_mismatch"
        return _request(
            version,
            SetGraphicsObjectEdit(payload.track_id, payload.object),
            "Update graphics object",
            payload.object.id,
        )
    if isinstance(payload, SetGraphicsFadeCommandPayload):
        return _request(
            version,
            SetGraphicsFadeEdit(
                payload.track_id,
                payload.object_id,
                payload.fade,
            ),
            "Set graphics fade",
            payload.object_id,
        )
    if isinstance(payload, SetGraphicsTextAnimationCommandPayload):
        return _request(
            version,
            SetGraphicsTextAnimationEdit(
                payload.track_id,
                payload.object_id,
                payload.animation,
            ),
            "Set graphics text animation",
            payload.object_id,
        )
    if isinstance(payload, MoveGraphicsObjectCommandPayload):
        return _request(
            version,
            MoveGraphicsObjectEdit(
                payload.track_id,
                payload.object_id,
                payload.at,
            ),
            "Move graphics object",
            payload.object_id,
        )
    if isinstance(payload, TrimGraphicsObjectCommandPayload):
        operation: ProjectEditOperation = (
            TrimGraphicsObjectStartEdit(
                payload.track_id,
                payload.object_id,
                payload.at,
            )
            if payload.trim_start
            else TrimGraphicsObjectEndEdit(
                payload.track_id,
                payload.object_id,
                payload.at,
            )
        )
        return _request(
            version,
            operation,
            "Trim graphics object",
            payload.object_id,
        )
    if isinstance(payload, SplitGraphicsObjectCommandPayload):
        return _request(
            version,
            SplitGraphicsObjectEdit(
                payload.track_id,
                payload.object_id,
                payload.at,
                _uuid(),
            ),
            "Split graphics object",
            payload.object_id,
        )
    if isinstance(payload, DuplicateGraphicsObjectCommandPayload):
        return _request(
            version,
            DuplicateGraphicsObjectEdit(
                payload.track_id,
                payload.object_id,
                _uuid(),
                payload.at,
            ),
            "Duplicate graphics object",
            payload.object_id,
        )
    if isinstance(payload, RemoveGraphicsObjectsCommandPayload):
        return _request(
            version,
            RemoveGraphicsObjectsEdit(
                payload.track_id,
                payload.object_ids,
            ),
            "Delete graphics object",
            ",".join(payload.object_ids),
        )
    return "graphics_object_payload_invalid"
