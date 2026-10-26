"""Exact numeric text for the Inspector's Fraction-backed value fields.

Owner: ``movix.ui`` (private). The persistent values are exact
:class:`~fractions.Fraction` values, so an editor that shows a rounded float
would silently rewrite them when the field is merely focused and left. These
two helpers are the single text conversion used by the panels that edit exact
values, keeping a lossless round-trip for the accepted Project value.
"""

from __future__ import annotations

from fractions import Fraction

__all__: list[str] = []


def _fraction_text(value: Fraction) -> str:
    """Render one exact value as the shortest legal field text."""

    if not isinstance(value, Fraction):
        raise TypeError("value must be an exact Fraction")
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


def _parse_fraction(text: str) -> Fraction | None:
    """Parse one field's exact text (fraction or decimal) or return ``None``."""

    candidate = text.strip()
    if not candidate:
        return None
    try:
        return Fraction(candidate)
    except (ValueError, ZeroDivisionError, ArithmeticError):
        return None
