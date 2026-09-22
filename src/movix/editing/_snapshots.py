"""Frozen JSON helpers for editing error details and history snapshots."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypeAlias


@dataclass(frozen=True, slots=True)
class FrozenJSONList:
    items: tuple[FrozenJSONValue, ...]


@dataclass(frozen=True, slots=True)
class FrozenJSONDict:
    items: tuple[tuple[str, FrozenJSONValue], ...]


FrozenJSONValue: TypeAlias = (
    None | bool | int | float | str | FrozenJSONList | FrozenJSONDict
)


def freeze_json(value: object) -> FrozenJSONValue:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, list):
        return FrozenJSONList(tuple(freeze_json(item) for item in value))
    if isinstance(value, Mapping):
        source_items: list[tuple[str, object]] = []
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("JSON object keys must be strings")
            source_items.append((key, item))
        frozen_items = tuple(
            (key, freeze_json(item)) for key, item in sorted(source_items)
        )
        return FrozenJSONDict(frozen_items)
    raise TypeError("value must be JSON-compatible")


def thaw_json(value: FrozenJSONValue) -> object:
    if isinstance(value, FrozenJSONList):
        return [thaw_json(item) for item in value.items]
    if isinstance(value, FrozenJSONDict):
        return {key: thaw_json(item) for key, item in value.items}
    return value


__all__ = [
    "FrozenJSONDict",
    "FrozenJSONList",
    "FrozenJSONValue",
    "freeze_json",
    "thaw_json",
]
