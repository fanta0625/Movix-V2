from __future__ import annotations

from dataclasses import fields, is_dataclass
from enum import Enum
from fractions import Fraction
from typing import Any

from movix.core import FrameRate, Time, TimeRange
from movix.program import ProgramEvaluationResult


def time_from_json(value: object) -> Time:
    if not isinstance(value, dict):
        raise TypeError("vector Time must be an object")
    if set(value) != {"value", "timescale"}:
        raise ValueError("vector Time must contain exactly value/timescale")
    numerator = value["value"]
    denominator = value["timescale"]
    if (
        isinstance(numerator, bool)
        or not isinstance(numerator, int)
        or isinstance(denominator, bool)
        or not isinstance(denominator, int)
        or denominator <= 0
    ):
        raise ValueError("vector Time must contain exact integer values")
    exact = Fraction(numerator, denominator)
    if exact.numerator != numerator or exact.denominator != denominator:
        raise ValueError("vector Time must use its simplest rational form")
    return Time(numerator, denominator)


def fraction_from_json(value: object) -> Fraction:
    if not isinstance(value, dict):
        raise TypeError("vector Fraction must be an object")
    if set(value) != {"numerator", "denominator"}:
        raise ValueError(
            "vector Fraction must contain exactly numerator/denominator"
        )
    return Fraction(value["numerator"], value["denominator"])


def result_to_vector_value(result: ProgramEvaluationResult) -> dict[str, Any]:
    if not is_dataclass(result):
        raise TypeError("Program result must be a dataclass instance")
    return {
        field.name: (
            "echo_input_exact"
            if field.name == "correlation"
            else _to_vector_value(getattr(result, field.name))
        )
        for field in fields(result)
    }


def _to_vector_value(value: object) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Time):
        exact = value.to_fraction()
        return {
            "value": exact.numerator,
            "timescale": exact.denominator,
        }
    if isinstance(value, TimeRange):
        return {
            "start": _to_vector_value(value.start),
            "duration": _to_vector_value(value.duration),
        }
    if isinstance(value, FrameRate):
        return {
            "numerator": value.numerator,
            "denominator": value.denominator,
        }
    if isinstance(value, Fraction):
        return {
            "numerator": value.numerator,
            "denominator": value.denominator,
        }
    if is_dataclass(value) and not isinstance(value, type):
        projected: dict[str, Any] = {}
        for field in fields(value):
            item = getattr(value, field.name)
            # An empty effect stack is the neutral/default layer value; vectors
            # keep it implicit so existing expectations stay diff-free.
            if field.name == "effects" and item == ():
                continue
            # No audio fade is the neutral/default value; vectors keep it
            # implicit so existing expectations stay diff-free.
            if field.name == "fade" and item is None:
                continue
            # No creative LUT is the neutral/default value; vectors keep it
            # implicit so existing expectations stay diff-free.
            if field.name == "lut" and item is None:
                continue
            projected[field.name] = _to_vector_value(item)
        return projected
    if isinstance(value, tuple):
        return [_to_vector_value(item) for item in value]
    if isinstance(value, list):
        return [_to_vector_value(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): _to_vector_value(item) for key, item in value.items()
        }
    if value is None or isinstance(value, (str, int, bool)):
        return value
    raise TypeError(f"unsupported vector projection type: {type(value).__name__}")
