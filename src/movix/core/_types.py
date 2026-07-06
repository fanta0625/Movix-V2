from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from typing import Mapping, TypeAlias

EntityId: TypeAlias = str
SecondsValue: TypeAlias = int | str | Decimal | Fraction
JSONValue: TypeAlias = (
    None | bool | int | float | str | list["JSONValue"] | dict[str, "JSONValue"]
)
Metadata: TypeAlias = Mapping[str, JSONValue]

