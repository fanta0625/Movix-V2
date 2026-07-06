from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from math import isfinite
from types import MappingProxyType

from ._types import EntityId, JSONValue, Metadata
from .errors import CoreError, ErrorCode
from .time import Time, TimeRange

_METADATA_NAMESPACES = ("movix.", "plugin.", "adapter.")


def validate_entity_id(value: object) -> EntityId:
    if not isinstance(value, str) or not value.strip():
        raise CoreError(
            ErrorCode.INVALID_ID,
            "Entity ID must be a non-empty string",
            details={"value": repr(value)},
        )
    return value


def validate_optional_duration(value: object) -> Time | None:
    if value is None:
        return None
    if not isinstance(value, Time) or value <= Time.zero():
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Stream duration must be a Time greater than zero",
            details={"duration": repr(value)},
        )
    return value


def validate_entity_time_range(
    value: object, *, field: str, entity_id: EntityId
) -> TimeRange:
    if not isinstance(value, TimeRange):
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            f"{field} must be a TimeRange",
            entity_id=entity_id,
            path=field,
            details={"value": repr(value)},
        )
    if value.start < Time.zero():
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            f"{field} start must not be negative",
            entity_id=entity_id,
            path=field,
            details={"start": repr(value.start)},
        )
    return value


def validate_metadata(value: Metadata | None) -> dict[str, JSONValue]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise _metadata_error("Metadata must be a mapping", path="metadata")

    cloned: dict[str, JSONValue] = {}
    active: set[int] = {id(value)}
    for key, item in value.items():
        if not isinstance(key, str) or not _valid_namespace(key):
            raise _metadata_error(
                "Metadata key must use a supported namespace",
                path=f"metadata.{key!s}",
            )
        cloned[key] = _clone_json(item, path=f"metadata.{key}", active=active)
    return cloned


def metadata_snapshot(value: dict[str, JSONValue]) -> Metadata:
    return MappingProxyType(deepcopy(value))


def _valid_namespace(key: str) -> bool:
    return any(key.startswith(prefix) and len(key) > len(prefix) for prefix in _METADATA_NAMESPACES)


def _clone_json(value: object, *, path: str, active: set[int]) -> JSONValue:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if not isfinite(value):
            raise _metadata_error("Metadata numbers must be finite", path=path)
        return value
    if isinstance(value, list):
        return _clone_sequence(value, path=path, active=active)
    if isinstance(value, Mapping):
        return _clone_mapping(value, path=path, active=active)
    raise _metadata_error(
        "Metadata contains a non-JSON value",
        path=path,
        value_type=type(value).__name__,
    )


def _clone_sequence(
    value: list[object], *, path: str, active: set[int]
) -> list[JSONValue]:
    marker = id(value)
    if marker in active:
        raise _metadata_error("Metadata cannot contain cycles", path=path)
    active.add(marker)
    try:
        return [
            _clone_json(item, path=f"{path}[{index}]", active=active)
            for index, item in enumerate(value)
        ]
    finally:
        active.remove(marker)


def _clone_mapping(
    value: Mapping[object, object], *, path: str, active: set[int]
) -> dict[str, JSONValue]:
    marker = id(value)
    if marker in active:
        raise _metadata_error("Metadata cannot contain cycles", path=path)
    active.add(marker)
    try:
        cloned: dict[str, JSONValue] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise _metadata_error(
                    "Metadata object keys must be strings",
                    path=path,
                )
            cloned[key] = _clone_json(item, path=f"{path}.{key}", active=active)
        return cloned
    finally:
        active.remove(marker)


def _metadata_error(
    message: str, *, path: str, value_type: str | None = None
) -> CoreError:
    details: dict[str, JSONValue] = {}
    if value_type is not None:
        details["value_type"] = value_type
    return CoreError(
        ErrorCode.INVALID_METADATA,
        message,
        path=path,
        details=details,
    )
